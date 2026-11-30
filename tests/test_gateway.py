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

    def test_event_summary_uses_only_explicit_input_or_sample(self):
        import io
        import json
        (u.STATE / "n8n").mkdir()
        (u.STATE / "n8n" / "webhook.key").write_text("test")
        with patch.object(u, "urlopen", return_value=io.BytesIO(b'{"summary":"One event.","results":[]}')) as post:
            for command in ("summarize validated events", "summarize validated events: []", "summarize validated events: invalid"):
                self.assertEqual(self.run_task(command)["status"], "clarifying")
            post.assert_not_called()
            result = self.run_task('summarize validated events: [{"event_id":"live","amount":7}]')
            self.assertEqual(result["answer"], "One event.")
            request = post.call_args.args[0]
            self.assertEqual(json.loads(request.data)["events"], [{"event_id":"live","amount":7}])
            self.assertEqual(request.full_url, "http://127.0.0.1:15678/webhook/ultron-events")

    def test_memory_clarification_and_correction(self):
        def follow(parent, command):
            return u.run(u.save({"id":uuid.uuid4().hex, "command":command, "parent":parent["id"]}, "planning"))
        with patch.object(u, "memory_reading", side_effect=["first", "second", "third"]) as measure:
            question = self.run_task("how much RAM is used?")
            self.assertEqual(question["status"], "clarifying")
            gateway = follow(question, "no how much ram are you currently consuming")
            self.assertEqual(gateway["intent"]["target"], "gateway")
            model = follow(gateway, "actually the model")
            self.assertEqual(follow(model, "check again")["answer"], "third")
            self.assertEqual([c.args[0] for c in measure.call_args_list], ["gateway","model","model"])
            self.assertNotIn("intent", follow(model, "what time is it"))
            self.assertIsNone(u.memory_intent("how much RAM should I buy?", {}))

    def test_checkout_check_uses_live_metadata(self):
        with patch.dict(os.environ, {"ULTRON_REPO_STATUS": '{"Datax":"approved"}'}), patch.object(u.connectors, "git", side_effect=["abc123", "def456"]) as git:
            for head in ("abc123", "def456"):
                result = self.run_task("check the Datax repo once in the GIT")
                self.assertIn(head, result["answer"])
                git.assert_called_with("approved", "rev-parse", "--short", "HEAD")
            self.assertIn("Specify", self.run_task("check unknown repo")["answer"])
            self.assertEqual(git.call_count, 2)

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

