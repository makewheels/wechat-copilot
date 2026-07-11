import unittest

import feishu_copilot


class CommandParsingTests(unittest.TestCase):
    def test_command_body_supports_colon_and_space(self):
        self.assertEqual(feishu_copilot.command_body("记: 她不吃辣", ("记:", "记 ")), "她不吃辣")
        self.assertEqual(feishu_copilot.command_body("记 她不吃辣", ("记:", "记 ")), "她不吃辣")


if __name__ == "__main__":
    unittest.main()
