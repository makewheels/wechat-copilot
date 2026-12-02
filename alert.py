#!/usr/bin/env python3
"""盯人提醒：watchlist 里的人发了新消息 → 推飞书，并附军师建议。

和 watch.py 的区别：
- 数据源直读微信本地库（wxsrc），不依赖 WeFlow，Mac / Windows 同一套代码；
- 只在**对方发来新消息**时提醒，自己发的不报；
- 每条提醒**都带建议**：她用一段话说明她现在想啥、下一步怎么接（不是只转发原文）。

用法：
    python3 alert.py --once        # 立刻检查一次（测试）
    python3 alert.py --once --dry-run  # 只打印，不推群
    python3 alert.py --interval 120  # 常驻，每 120 秒一轮
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import time
from pathlib import Path

import wxsrc
import core
from feishu_push import push

ROOT = Path(__file__).resolve().parent
WATCHLIST = ROOT / "data" / "watchlist.json"
STATE = ROOT / "data" / "alert_state.json"

TYPE_LABEL = {3: "图片", 34: "语音", 43: "视频", 47: "表情", 49: "链接/文件", 10000: "系统消息"}


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def describe(msg: dict) -> str:
    text = (msg.get("text") or "").strip()
    if text.startswith("<"):
        base = msg.get("type", 0) & 0xFFFFFFFF
        return f"[{TYPE_LABEL.get(base, '非文本')}]"
    return text.replace("\n", " ")[:120]


def to_core_msgs(data: dict) -> list[dict]:
    """wxsrc 的消息 → core 的 {ts, who, text} 结构。"""
    mine = data.get("my_wxid")
    out = []
    for m in data.get("messages") or []:
        text = (m.get("text") or "").strip()
        if not text or text.startswith("<"):
            text = f"[{TYPE_LABEL.get(m.get('type', 0) & 0xFFFFFFFF, '非文本')}]"
        out.append({
            "ts": int(m.get("create_time") or 0),
            "who": "我" if m.get("sender") == mine else "她",
            "text": text,
        })
    return out


def _chat(system: str, user: str) -> str:
    """军师模型：优先阿里云百炼 Token Plan（qwen3.8-max），失败再回落火山方舟。"""
    key = os.environ.get("TOKEN_PLAN_API_KEY", "")
    if key:
        import json as _json
        import urllib.request
        base = os.environ.get("TOKEN_PLAN_BASE_URL", "https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1")
        model = os.environ.get("TOKEN_PLAN_MODEL", "qwen3.8-max")
        payload = {"model": model, "temperature": 0.7, "max_tokens": 900,
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        req = urllib.request.Request(
            base.rstrip("/") + "/chat/completions",
            data=_json.dumps(payload, ensure_ascii=False).encode(),
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=300) as resp:
            body = _json.load(resp)
        return (body["choices"][0]["message"].get("content") or "").strip()
    return core.call_qwen(core.load_env(), system, user)


def suggest(name: str, data: dict, fresh: list[dict]) -> str:
    """调军师给建议：她现在想啥、下一步怎么接。失败也要返回可读原因，不能只剩转发。"""
    try:
        env = core.load_env()
        profile_path = core.contact_dir(name) / "profile.md"
        profile = profile_path.read_text(encoding="utf-8") if profile_path.exists() else ""
        msgs = to_core_msgs(data)
        her_latest = " / ".join(m["text"] for m in to_core_msgs({"messages": fresh, "my_wxid": data.get("my_wxid")}))
        time_ctx = f"今天 {datetime.date.today()}。她刚发了新消息。"
        user = core.build_user(name, profile, "", core.fmt_transcript(msgs, 15), her_latest, time_ctx)
        return _chat(core.build_system(), user).strip()
    except Exception as exc:  # noqa: BLE001 - 建议失败不能吞掉提醒本身
        return f"（建议生成失败：{type(exc).__name__}: {exc}）"


def check_once(verbose: bool = True, dry_run: bool = False) -> int:
    watch = load_json(WATCHLIST, [])
    if not watch:
        if verbose:
            print("watchlist 为空，先写 data/watchlist.json")
        return 0

    state = load_json(STATE, {})
    sent = 0
    for entry in watch:
        name = entry["name"] if isinstance(entry, dict) else str(entry)
        try:
            data = wxsrc.recent(name=name, limit=5)
        except Exception as exc:  # noqa: BLE001 - 单个对象失败不影响其他人
            print(f"[alert] {name}: 读取失败 {type(exc).__name__}: {exc}", file=sys.stderr)
            continue
        if not data or not data.get("messages"):
            continue

        last_seen = int(state.get(name, {}).get("last_sort_seq", 0))
        fresh = [m for m in reversed(data["messages"])  # 时间正序
                 if int(m.get("sort_seq") or 0) > last_seen
                 and m.get("sender") != data.get("my_wxid")]
        max_seq = max((int(m.get("sort_seq") or 0) for m in data["messages"]), default=0)
        if not fresh:
            state[name] = {"last_sort_seq": max(last_seen, max_seq),
                           "last_check": int(time.time())}
            continue

        lines = []
        for m in fresh:
            ts = datetime.datetime.fromtimestamp(m.get("create_time") or 0).strftime("%H:%M")
            lines.append(f"{ts}  {describe(m)}")
        advice = suggest(name, data, fresh)
        body = f"**{name}**\n" + "\n".join(lines) + "\n\n---\n**建议**\n" + advice
        try:
            if dry_run:
                print("[dry-run]\n" + body + "\n")
            else:
                push(body, markdown=True)
            sent += 1
        except Exception as exc:  # noqa: BLE001
            print(f"[alert] {name}: 推送失败 {type(exc).__name__}: {exc}", file=sys.stderr)
            continue
        state[name] = {"last_sort_seq": max(last_seen, max_seq), "last_check": int(time.time())}
        if verbose:
            print(f"[alert] {name}: {len(fresh)} 条新消息已推送")

    save_json(STATE, state)
    return sent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--interval", type=int, default=120)
    args = ap.parse_args()

    if args.once:
        check_once(dry_run=args.dry_run)
        return 0
    print(f"[alert] 常驻，每 {args.interval}s 检查一次（Ctrl+C 停）", flush=True)
    while True:
        try:
            check_once()
        except Exception as exc:  # noqa: BLE001 - 常驻进程要能自愈
            print(f"[alert] 本轮失败 {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())