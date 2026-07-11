import tempfile
import unittest
from pathlib import Path
from unittest import mock

import dialog_memory


class DialogMemoryTests(unittest.TestCase):
    def test_history_is_scoped_and_resettable(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.object(
                dialog_memory, "STATE", Path(td) / "dialogs.jsonl"):
            dialog_memory.append("chat-a", "甲", "user", "第一问")
            dialog_memory.append("chat-a", "甲", "assistant", "第一答")
            dialog_memory.append("chat-a", "乙", "user", "别人的")
            self.assertEqual([x["content"] for x in dialog_memory.load("chat-a", "甲")],
                             ["第一问", "第一答"])
            dialog_memory.reset("chat-a", "甲")
            dialog_memory.append("chat-a", "甲", "user", "新问题")
            self.assertEqual([x["content"] for x in dialog_memory.load("chat-a", "甲")],
                             ["新问题"])


if __name__ == "__main__":
    unittest.main()
