"""读微信本地库：单个会话最近 N 条（秒级，不跑全量导出）。

从 wechat-vault 的 windows/wxtail.py 改造而来，供 alert.py / coach.py 直接调用。
数据源是微信 4.x 加密库，用 wcdb_snapshot 在内存解密，不落地明文。

编程接口：
    import wxsrc
    data = wxsrc.recent(name="万骞奥博", limit=20)
    data["messages"]  # [{sort_seq, create_time, text, sender, is_send, type}, ...] 时间倒序

命令行：
    python3 wxsrc.py --name 万骞奥博 --limit 20
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import sys
from pathlib import Path

_VAULT = os.environ.get("WECHAT_VAULT_WINDOWS") or str(Path.home() / "workspace/tools/wechat-vault/windows")
sys.path.insert(0, _VAULT)

import wcdb_snapshot as ws  # noqa: E402
from export_snapshot import decode_content  # noqa: E402


def find_db_storage() -> Path:
    base = Path.home() / "Library/Containers/com.tencent.xinWeChat/Data/Documents/xwechat_files"
    account = os.environ.get("WECHAT_ACCOUNT_ID")
    if account and base.exists():
        for cand in base.glob(f"{account}*/db_storage"):
            return cand
    if os.name == "nt":
        win_base = Path(os.environ.get("USERPROFILE", Path.home())) / "Documents" / "xwechat_files"
        if win_base.exists():
            for cand in win_base.glob("*/db_storage"):
                return cand
    root = ws.find_db_storage()
    if not root:
        raise RuntimeError("找不到 db_storage，先确认微信已登录")
    return Path(root)


def _open(path: Path, passphrase: bytes):
    con, _stats = ws.open_memory(path, passphrase)
    return con


def _resolve(contact_con, name: str) -> list[tuple[str, str]]:
    hits = []
    for username, remark, nick in contact_con.execute(
            "select username, remark, nick_name from contact"):
        if name in f"{remark or ''}{nick or ''}":
            hits.append((username, remark or nick or username))
    return hits


def recent(name: str | None = None, wxid: str | None = None, limit: int = 20,
           db_storage: str | None = None) -> dict:
    if not name and not wxid:
        raise ValueError("需要 name 或 wxid")

    passphrase = ws.load_passphrase()
    root = Path(db_storage) if db_storage else find_db_storage()
    contact_con = _open(root / "contact" / "contact.db", passphrase)

    targets = [(wxid, wxid)] if wxid else _resolve(contact_con, name or "")
    if not targets:
        return {"error": "找不到这个联系人", "messages": []}

    wxid, label = targets[0]
    md5 = hashlib.md5(wxid.encode()).hexdigest()
    my_wxid = os.environ.get("WECHAT_ACCOUNT_ID")
    if not my_wxid:
        for part in root.parts:
            if part.startswith("wxid_"):
                my_wxid = part.rsplit("_", 1)[0]
                break

    for path in sorted((root / "message").glob("message_[0-9]*.db")):
        con = _open(path, passphrase)
        row = con.execute("select name from sqlite_master where type='table' and name = ?",
                          (f"Msg_{md5}",)).fetchone()
        if not row:
            continue
        table = row[0]
        names = {rowid: user for rowid, user in con.execute("select rowid, user_name from Name2Id")}
        rows = con.execute(
            f'select local_id, server_id, local_type, sort_seq, real_sender_id, create_time, '
            f'message_content, compress_content, packed_info_data from "{table}" '
            f'order by sort_seq desc limit ?', (limit,)).fetchall()

        messages = []
        for local_id, server_id, ltype, sort_seq, sender_id, ctime, content, compress, packed in rows:
            text = decode_content(compress) if compress else decode_content(content)
            sender = names.get(sender_id, "")
            messages.append({
                "local_id": local_id,
                "type": ltype,
                "sort_seq": sort_seq,
                "sender": sender,
                "is_send": (sender == my_wxid) if my_wxid else None,
                "create_time": ctime,
                "text": (text or "").strip(),
            })
        return {"wxid": wxid, "label": label, "db": path.name, "table": table,
                "my_wxid": my_wxid, "messages": messages}

    return {"error": f"{wxid} 的表 Msg_{md5} 没找到", "messages": []}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name")
    ap.add_argument("--wxid")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--db-storage")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    data = recent(name=args.name, wxid=args.wxid, limit=args.limit, db_storage=args.db_storage)
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
        return 0 if data.get("messages") else 1

    if not data.get("messages"):
        print(data.get("error", "没有消息"))
        return 1
    print(f"{data['label']} ({data['wxid']}) · {data['db']}/{data['table']} · 最近 {len(data['messages'])} 条")
    for m in reversed(data["messages"]):
        ts = datetime.datetime.fromtimestamp(m["create_time"] or 0).strftime("%m-%d %H:%M")
        who = "?" if m["is_send"] is None else ("我" if m["is_send"] else "对方")
        t = m["text"].replace("\n", " ")
        if t.startswith("<"):
            t = "[非文本消息]"
        print(f"{ts} {who}: {t[:160]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())