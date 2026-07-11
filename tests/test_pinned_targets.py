import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pinned_targets


class PinnedTargetsTests(unittest.TestCase):
    def test_sync_maps_unique_weflow_sessions(self):
        sessions = [
            {"name": "甲", "username": "wxid_a", "is_group": False, "ts": 1},
            {"name": "群聊", "username": "room@chatroom", "is_group": True, "ts": 2},
        ]
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(pinned_targets, "STATE", Path(td) / "pinned.json"), \
                mock.patch("pinned_targets.weflow.chat_sessions", return_value=sessions):
            rows, missing = pinned_targets.sync_from_weflow({}, ["甲", "群聊", "不存在"], {})
            self.assertEqual([x["session_id"] for x in rows], ["wxid_a", "room@chatroom"])
            self.assertEqual(missing, ["不存在"])
            self.assertEqual(pinned_targets.names({}), ["甲", "群聊"])


if __name__ == "__main__":
    unittest.main()
