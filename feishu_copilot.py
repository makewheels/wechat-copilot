#!/usr/bin/env python3
"""陪聊·飞书：你私聊 bot 跟军师讨论；"她说的话"由 auto.py 自动从微信读，不走这里。

简单确定的四条路（不靠模型路由瞎猜）：
  ① 指令：主动 / 拉 / 切 <对象> / 置顶 <对象1、对象2>
  ② 归档：「记:」记她；「我记:」记自己；「意图:」和「反馈:」回喂军师
  ③「清空对话」清掉当前对象的飞书短期上下文
  ④ 其它一律 → 跟军师连续讨论（带微信上下文 + 最近飞书多轮）

启动：uv run python feishu_copilot.py
前提：lark-cli 配好 + 控制台开 im.message.receive_v1 + WeFlow 在跑。
"""
import json
import logging
import os
import subprocess
from pathlib import Path

import core
import chat_copilot as cc
import dialog_memory
import feishu_push
import pinned_targets

HERE = Path(__file__).resolve().parent
logging.basicConfig(filename=str(HERE / "data" / "copilot.log"),
                    level=logging.INFO, format="%(asctime)s %(message)s")
TARGET = HERE / "data" / "copilot_target.json"
DEFAULT = cc._CFG.get("default_target") or next(iter(cc.known_targets()), "")


def get_target():
    if TARGET.exists():
        try:
            return json.loads(TARGET.read_text()).get("name", DEFAULT)
        except Exception:
            pass
    return DEFAULT


def set_target(name):
    TARGET.write_text(json.dumps({"name": name}, ensure_ascii=False))


def push(text, chat_id, md=True):
    return feishu_push.push(text, markdown=md, chat_id=chat_id)


def push_and_remember(text, chat_id, name):
    result = push(text, chat_id)
    if result.get("ok"):
        dialog_memory.append(chat_id, name, "assistant", text)
    return result


def suggestion_block(best, why, dbg, label="建议回复"):
    others = []
    for draft in dbg.get("drafts") or []:
        text = str(draft.get("text") or "").strip()
        ok, _ = cc.hard_ok(text)
        if ok and text and text != best and text not in others:
            others.append(text)
    body = f"👉 {label}：\n{best}\n\n（{why}）"
    if others:
        body += "\n\n备选：\n" + "\n".join(f"- {x}" for x in others[:2])
    return body


def parse_text(content: str) -> str:
    content = (content or "").strip()
    if content.startswith("{"):
        try:
            return (json.loads(content).get("text") or "").strip()
        except Exception:
            pass
    return content


def command_body(text, prefixes):
    for prefix in prefixes:
        if text.startswith(prefix):
            return text[len(prefix):].strip()
    return ""


def do_active(env, name, chat_id):
    msgs = cc.pull(env, name)
    tm = cc.timing(msgs)
    if not tm["send"]:
        push_and_remember(f"📿 主动 · {name}\n\n判断：今天先别主动\n\n{tm['why']}", chat_id, name)
        return
    best, why, dbg = cc.best_line(
        env, cc.fmt(msgs, 30), cc.voice_samples(msgs), "",
        profile=cc.load_profile(name), me=cc.load_me(), time_ctx=cc.time_context(msgs),
        intent="主动开场。别嘘寒问暖；由头只能用你俩真聊过的事或她画像里的真事，不许编造场景。",
        feedback=cc.feedback_context(name))
    if best:
        body = f"📿 主动 · {name}\n\n判断：可以发\n{tm['why']}\n\n{suggestion_block(best, why, dbg, '开场白')}"
    else:
        body = f"📿 主动 · {name}\n\n判断：可发，但没攒出像样的开场 → 先别硬发"
    push_and_remember(body, chat_id, name)


def do_pull(env, name, chat_id):
    """只处理真正位于末尾的新消息，绝不重新回复已接过的旧话。"""
    msgs = cc.pull(env, name)
    plan = cc.reply_plan(msgs)
    if plan["mode"] in {"empty", "wait"}:
        push_and_remember(f"🔔 接话 · {name}\n\n{plan['why']}", chat_id, name)
        return
    her = plan["her"]
    best, why, dbg = cc.best_line(env, cc.fmt(msgs, 30), cc.voice_samples(msgs), her,
                                  profile=cc.load_profile(name), me=cc.load_me(),
                                  time_ctx=cc.time_context(msgs), intent=plan["intent"],
                                  feedback=cc.feedback_context(name))
    title = "重新开场" if plan["mode"] == "active" else "接话"
    if best:
        quote = f"\n\n她说：{her}" if her else f"\n\n{plan['why']}"
        body = f"🔔 {title} · {name}{quote}\n\n{suggestion_block(best, why, dbg)}"
    else:
        body = f"🔔 {title} · {name}\n\n先别发：{dbg.get('gate', '没好接的')}"
    push_and_remember(body, chat_id, name)


def handle(env, text, chat_id):
    name = get_target()
    t = text.strip()

    # —— 路 ① 指令（短词，确定性，不靠 glm 猜）——
    if t.startswith("切 "):
        new = t[2:].strip()
        known = cc.known_targets()
        if new in known:
            set_target(new)
            push(f"已切到 **{new}**", chat_id)
        else:
            push(f"不认识「{new}」，已知：{'、'.join(known)}", chat_id)
        return
    if t in ("主动", "开场", "主动发", "我想发", "我要发"):
        do_active(env, name, chat_id)
        return
    if t in ("拉", "最新", "读", "看看"):
        do_pull(env, name, chat_id)
        return
    if t in ("置顶", "置顶列表"):
        current = cc.known_targets()
        push("当前关注：" + ("、".join(current) if current else "（空）") +
             "\n\n更新格式：置顶 张三、李四、某个群", chat_id)
        return
    if t.startswith("置顶 ") or t.startswith("同步置顶 "):
        raw = t.split(" ", 1)[1]
        requested = pinned_targets.parse_names(raw)
        rows, missing = pinned_targets.sync_from_weflow(env, requested, cc._CFG)
        text = "✅ 已关注：" + ("、".join(x["name"] for x in rows) or "（无）")
        if missing:
            text += "\n⚠️ 没唯一匹配：" + "、".join(missing)
        push(text, chat_id)
        return
    if t == "清空对话":
        dialog_memory.reset(chat_id, name)
        push(f"✅ 已清空和 **{name}** 有关的飞书短期上下文", chat_id)
        return

    # —— 路 ② 归档（明确前缀，不靠 glm 猜）——
    if t.startswith("记:") or t.startswith("记：") or t.startswith("记 "):
        body = command_body(t, ("记:", "记：", "记 "))
        cc.append_fact(name, body)
        push(f"✅ 记进 **{name}** 的画像了", chat_id)
        return
    if t.startswith("我记:") or t.startswith("我记："):
        body = command_body(t, ("我记:", "我记："))
        cc.append_me(body)
        push("✅ 记进你自己的画像", chat_id)
        return
    if t.startswith("意图:") or t.startswith("意图："):
        body = command_body(t, ("意图:", "意图："))
        cc.append_line(name, "intents.jsonl", {"note": body})
        push("✅ 记下你的想法/意图", chat_id)
        return
    if t.startswith("反馈:") or t.startswith("反馈："):
        body = command_body(t, ("反馈:", "反馈："))
        cc.append_line(name, "feedback.jsonl", {"note": body})
        push("✅ 记下反馈，军师会越用越准", chat_id)
        return

    # —— 路 ④ 其它一律：带最近飞书多轮跟军师讨论 ——
    history = dialog_memory.load(chat_id, name)
    answer = cc.consult(env, name, t, dialog_history=history)
    result = push(answer, chat_id)
    if result.get("ok"):
        dialog_memory.append(chat_id, name, "user", t)
        dialog_memory.append(chat_id, name, "assistant", answer)


def main():
    env = core.load_env()
    cli = feishu_push._env().get("LARK_CLI", "lark-cli")
    cenv = dict(os.environ)
    cenv["PATH"] = cenv.get("PATH", "") + ":" + str(Path(cli).parent)
    cenv.pop("HERMES_HOME", None)
    cenv.pop("OPENCLAW_HOME", None)

    logging.info("陪聊·飞书启动")
    print(f"陪聊·飞书启动，默认对象={get_target()}。飞书私聊 bot 即可（Ctrl+C 停）")
    proc = subprocess.Popen(
        [cli, "event", "consume", "im.message.receive_v1", "--as", "bot", "--quiet"],
        stdout=subprocess.PIPE, stdin=subprocess.PIPE, env=cenv, text=True)
    for line in proc.stdout:
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except Exception:
            continue
        payload = ev.get("data") or ev.get("event") or ev
        chat_id = payload.get("chat_id") or ""
        q = parse_text(payload.get("content", ""))
        if not chat_id or not q:
            continue
        logging.info(f"收到 chat={chat_id}: {q[:50]}")
        try:
            handle(env, q, chat_id)
        except Exception as e:
            logging.error(f"处理失败: {e}")
            try:
                push(f"⚠️ 出错了：{e}", chat_id)
            except Exception:
                pass


if __name__ == "__main__":
    main()
