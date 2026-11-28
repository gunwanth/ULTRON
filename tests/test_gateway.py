import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
import ultron as u

class GatewayTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, {"DATABASE_URL":"","ULTRON_GOOGLE_TOKEN":"","ULTRON_MCP_URL":"","ULTRON_REPOS":"","ULTRON_JOB_BOARDS":"","ULTRON_SHARE_NOTES":""})
        self.env.start()
        self.addCleanup(self.env.stop)
        room=patch.object(u,"local_model_has_room",return_value=True)
        room.start()
        self.addCleanup(room.stop)
        self.old = u.STATE
        u.STATE = Path(self.tmp.name)
        self.addCleanup(setattr,u,"STATE",self.old)
        u.initialize()

    def run_task(self, cmd):
        return u.run(u.save({"id":uuid.uuid4().hex,"command":cmd},"planning"))

    def test_clock(self):
        self.assertEqual(self.run_task("time")["status"],"verified")

    def test_wake_phrase_without_model(self):
        with patch.object(u, "local_model_has_room", return_value=False):
            for phrase in ("hey ultron", "Hey, ULTRON!", "Ultron?", "hello", "Hi!"):
                self.assertEqual(self.run_task(phrase)["status"], "verified")
            self.assertEqual(self.run_task("Hey Ultron, explain recursion")["status"], "busy")

    def test_scoped_notes(self):
        root = u.STATE/"notes"
        root.mkdir()
        (root/"exam.md").write_text("Interview tomorrow")
        os.environ["ULTRON_NOTE_FOLDERS"] = str(root)
        self.assertIn("Interview tomorrow",self.run_task("search notes interview")["answer"])
        self.assertNotIn("search_notes",[x["function"]["name"] for x in u.tools()])

    def test_revision_and_no_duplicate(self):
        task = u.save({"id":"t","command":"draft","expires":9999999999,
            "action":{"to":"test@example.org","subject":"Test","body":"Hello"}},"review")
        with patch.object(u,"google") as google:
            google.return_value.users.return_value.messages.return_value.send.return_value.execute.return_value={"id":"msg"}
            self.assertEqual(u.approve("t",task["revision"])["evidence"],"msg")
            with self.assertRaises(ValueError):
                u.approve("t",task["revision"])
            google.assert_called_once()

    def test_mock_tool_round_trip(self):
        responses=[{"message":{"role":"assistant","tool_calls":[{"function":{"name":"clock","arguments":{}}}]}},
                   {"message":{"role":"assistant","content":"The time was retrieved."}}]
        with patch.object(u,"rpc",side_effect=responses):
            self.assertEqual(self.run_task("Check the clock please")["steps"],["clock"])

    def test_unknown_tool(self):
        with patch.object(u,"rpc",return_value={"message":{"tool_calls":[{"function":{"name":"other","arguments":{}}}]}}):
            self.assertEqual(self.run_task("run something")["status"],"failed")

