import datetime
import unittest
from unittest import mock

import chat_copilot as cc


class ReplyPlanTests(unittest.TestCase):
    def test_waits_when_my_message_is_latest(self):
        now = int(datetime.datetime.now().timestamp())
        plan = cc.reply_plan([{"ts": now, "who": "她", "text": "你好"},
                              {"ts": now + 1, "who": "我", "text": "你好呀"}])
        self.assertEqual(plan["mode"], "wait")

    def test_uses_only_actual_latest_incoming_message(self):
        now = int(datetime.datetime.now().timestamp())
        plan = cc.reply_plan([{"ts": now, "who": "她", "text": "最新一句"}])
        self.assertEqual(plan["mode"], "reply")
        self.assertEqual(plan["her"], "最新一句")

    def test_stale_chat_becomes_new_opener(self):
        old = int((datetime.datetime.now() - datetime.timedelta(days=2)).timestamp())
        plan = cc.reply_plan([{"ts": old, "who": "她", "text": "旧消息"}])
        self.assertEqual(plan["mode"], "active")
        self.assertEqual(plan["her"], "")


class PromptContextTests(unittest.TestCase):
    def test_draft_includes_explicit_feedback(self):
        captured = {}

        def fake_call(_env, system, user, **_kwargs):
            captured.update(system=system, user=user)
            return '{"drafts":[{"text":"行呀","why":"自然"}]}'

        with mock.patch("chat_copilot.call_ark", side_effect=fake_call):
            cc.gen_drafts({}, "她: 你好", ["哈哈"], "你好", feedback="- 别太油")
        self.assertIn("别太油", captured["user"])

    def test_consult_includes_feishu_history(self):
        captured = {}

        def fake_call(_env, system, user, **_kwargs):
            captured.update(system=system, user=user)
            return "换好了"

        history = [{"role": "assistant", "content": "上一条建议"},
                   {"role": "user", "content": "太正式了"}]
        patches = [
            mock.patch("chat_copilot.pull", return_value=[]),
            mock.patch("chat_copilot.load_profile", return_value=""),
            mock.patch("chat_copilot.load_me", return_value=""),
            mock.patch("chat_copilot.feedback_context", return_value="- 更自然"),
            mock.patch("chat_copilot.call_ark", side_effect=fake_call),
        ]
        with patches[0], patches[1], patches[2], patches[3], patches[4]:
            out = cc.consult({}, "某人", "换一条", dialog_history=history)
        self.assertEqual(out, "换好了")
        self.assertIn("上一条建议", captured["user"])
        self.assertIn("太正式了", captured["user"])
        self.assertIn("换一条", captured["user"])


if __name__ == "__main__":
    unittest.main()
