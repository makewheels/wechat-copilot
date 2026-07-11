import json
import unittest
from unittest import mock

import core


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self.payload).encode()


class ChatCallTests(unittest.TestCase):
    def setUp(self):
        self.env = {"CHAT_API_KEY": "test", "CHAT_BASE_URL": "https://example.test/v3",
                    "CHAT_MODEL": "model"}

    def test_disables_thinking_and_returns_content(self):
        response = FakeResponse({"choices": [{"message": {"content": "  正常  "},
                                               "finish_reason": "stop"}]})
        with mock.patch("core.urllib.request.urlopen", return_value=response) as open_mock:
            self.assertEqual(core.call_chat(self.env, "sys", "user", max_tokens=99), "正常")
        request = open_mock.call_args.args[0]
        body = json.loads(request.data)
        self.assertEqual(body["thinking"], {"type": "disabled"})
        self.assertEqual(body["max_tokens"], 99)

    def test_empty_content_is_an_error_with_finish_reason(self):
        response = FakeResponse({"choices": [{"message": {"content": ""},
                                               "finish_reason": "length"}],
                                 "usage": {"completion_tokens": 120}})
        with mock.patch("core.urllib.request.urlopen", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "finish_reason=length"):
                core.call_chat(self.env, "sys", "user")


if __name__ == "__main__":
    unittest.main()
