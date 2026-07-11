"""置顶/关注会话的本地映射。

WeFlow 的公开会话接口没有置顶字段，所以 UI 识别出的名字需要在这里
一次性映射成稳定的会话 ID。映射保存在 gitignore 的 data/ 下。
"""
import datetime
import json
import re
from pathlib import Path

import weflow

HERE = Path(__file__).resolve().parent
STATE = HERE / "data" / "pinned_targets.json"


def _configured(config):
    contacts = config.get("contacts") or {}
    preferred = config.get("pinned_targets") or config.get("auto_targets") or list(contacts)
    return [{"name": name, "session_id": contacts.get(name, name)} for name in preferred]


def load(config):
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
        rows = data.get("targets") or []
        out = []
        for row in rows:
            name = str(row.get("name") or "").strip()
            sid = str(row.get("session_id") or "").strip()
            if name and sid:
                out.append({"name": name, "session_id": sid})
        if out:
            return out
    except Exception:
        pass
    return _configured(config)


def names(config):
    return [row["name"] for row in load(config)]


def resolve(name, config):
    contacts = config.get("contacts") or {}
    if name in contacts:
        return contacts[name]
    for row in load(config):
        if row["name"] == name:
            return row["session_id"]
    return name


def parse_names(text):
    return [x.strip() for x in re.split(r"[、,，\n]+", text or "") if x.strip()]


def save(rows):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    data = {"updated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "targets": rows}
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE)


def sync_from_weflow(env, requested, config):
    """把 UI 读到的会话名映射到 WeFlow session ID。返回 (rows, missing)。"""
    requested = list(dict.fromkeys(parse_names("、".join(requested))))
    configured = config.get("contacts") or {}
    sessions = weflow.chat_sessions(env, limit=1500)
    by_name = {}
    for session in sessions:
        by_name.setdefault(session["name"], []).append(session["username"])

    rows, missing = [], []
    for name in requested:
        if name in configured:
            rows.append({"name": name, "session_id": configured[name]})
            continue
        matches = by_name.get(name) or []
        if len(matches) == 1:
            rows.append({"name": name, "session_id": matches[0]})
        else:
            missing.append(name)
    if rows:
        save(rows)
    return rows, missing
