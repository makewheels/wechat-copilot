"""飞书里的短期多轮上下文。

状态只写到被 gitignore 的 data/feishu_dialogs.jsonl。auto.py 和
feishu_copilot.py 是两个进程，JSONL 追加比整文件覆盖更不容易互相踩。
"""
import json
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = HERE / "data" / "feishu_dialogs.jsonl"
MAX_CONTENT = 1800


def _clean(value):
    return str(value or "").strip()[:MAX_CONTENT]


def append(chat_id, name, role, content):
    chat_id, name, content = _clean(chat_id), _clean(name), _clean(content)
    if not chat_id or not name or not content:
        return
    STATE.parent.mkdir(parents=True, exist_ok=True)
    rec = {"ts": int(time.time()), "chat_id": chat_id, "name": name,
           "role": role, "content": content}
    with STATE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def load(chat_id, name, limit=10):
    if not STATE.exists():
        return []
    chat_id, name = _clean(chat_id), _clean(name)
    out = []
    for line in reversed(STATE.read_text(encoding="utf-8").splitlines()):
        try:
            rec = json.loads(line)
        except Exception:
            continue
        if rec.get("chat_id") != chat_id or rec.get("name") != name:
            continue
        if rec.get("role") == "reset":
            break
        if rec.get("role") in {"user", "assistant"} and rec.get("content"):
            out.append({"role": rec["role"], "content": rec["content"]})
        if len(out) >= limit:
            break
    return list(reversed(out))


def reset(chat_id, name):
    append(chat_id, name, "reset", "reset")
