from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import tempfile
import textwrap
import unittest

from helpers import FIXED_CLOCK, ROOT, make_fixture
from switchyard.acp import AcpClient, PermissionPolicy, ProtocolError


AGENT_PROGRAM = r'''
import json, os, sys, time
mode = os.environ.get("TEST_AGENT_MODE", "chunks")
session = "ses_test"
def send(obj):
    sys.stdout.write(json.dumps(obj, separators=(",", ":")) + "\n")
    sys.stdout.flush()
for line in sys.stdin:
    msg = json.loads(line)
    method = msg.get("method")
    rid = msg.get("id")
    if method == "initialize":
        send({"jsonrpc":"2.0","id":rid,"result":{"protocolVersion":1,"agentCapabilities":{"loadSession":False},"agentInfo":{"name":"protocol-double","version":"1"}}})
    elif method == "session/new":
        send({"jsonrpc":"2.0","id":rid,"result":{"sessionId":session}})
    elif method == "session/prompt":
        if mode == "malformed":
            sys.stdout.write("this is not json\n"); sys.stdout.flush(); break
        if mode == "eof":
            break
        if mode == "unknown_id":
            send({"jsonrpc":"2.0","id":999,"result":{}}); time.sleep(2); break
        if mode == "timeout":
            time.sleep(5)
            send({"jsonrpc":"2.0","id":rid,"result":{"stopReason":"end_turn"}}); break
        if mode == "wait_cancel":
            while True:
                control = json.loads(sys.stdin.readline())
                if control.get("method") == "session/cancel":
                    send({"jsonrpc":"2.0","id":rid,"result":{"stopReason":"cancelled"}})
                    break
            break
        if mode == "unknown_request":
            send({"jsonrpc":"2.0","id":81,"method":"example/unknown","params":{}})
            response = json.loads(sys.stdin.readline())
            assert response["error"]["code"] == -32601
        if mode == "chunks":
            send({"jsonrpc":"2.0","method":"session/update","params":{"sessionId":session,"update":{"sessionUpdate":"agent_thought_chunk","content":{"type":"text","text":"not an answer"}}}})
            send({"jsonrpc":"2.0","method":"session/update","params":{"sessionId":session,"update":{"sessionUpdate":"agent_message_chunk","content":{"type":"text","text":"first "}}}})
            send({"jsonrpc":"2.0","id":77,"method":"session/request_permission","params":{"sessionId":session,"toolCall":{"toolCallId":"tc","kind":"read","title":"read","locations":[{"path":os.getcwd()}]},"options":[{"optionId":"yes","kind":"allow_once"},{"optionId":"no","kind":"reject_once"}]}})
            response = json.loads(sys.stdin.readline())
            assert response["result"]["outcome"]["optionId"] == "yes"
            send({"jsonrpc":"2.0","method":"session/update","params":{"sessionId":session,"update":{"sessionUpdate":"agent_message_chunk","content":{"type":"text","text":"second"}}}})
        send({"jsonrpc":"2.0","id":rid,"result":{"stopReason":"end_turn"}})
    elif method == "session/cancel":
        if mode == "cancel":
            send({"jsonrpc":"2.0","id":msg.get("prompt_id", 3),"result":{"stopReason":"cancelled"}})
            # The real pending request id is learned below by remembering it.
        break
'''


class PermissionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="switchyard-perm-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "worktree"
        self.root.mkdir()
        (self.root / "file.txt").write_text("ok", encoding="utf-8")

    def call(self, role, kind="read", locations=None, raw=None, options=True):
        policy = PermissionPolicy(role, self.root)
        if locations is None:
            locations = [str(self.root / "file.txt")]
        params = {
            "toolCall": {
                "toolCallId": "tc1", "kind": kind, "title": kind,
                "locations": [{"path": p} for p in locations],
                "rawInput": raw if raw is not None else {},
            }
        }
        if options:
            params["options"] = [
                {"optionId": "allow", "kind": "allow_once"},
                {"optionId": "deny", "kind": "reject_once"},
            ]
        return policy.respond(params)

    def test_read_edit_and_safe_git_inside_worktree(self):
        result, decision = self.call("implementation", "edit")
        self.assertEqual(result["outcome"]["optionId"], "allow")
        self.assertTrue(decision["allowed"])
        raw = {"argv": ["git", "add", "--", "file.txt"], "cwd": str(self.root)}
        result, _ = self.call("implementation", "execute", locations=[str(self.root)], raw=raw)
        self.assertEqual(result["outcome"]["optionId"], "allow")
        raw = {"argv": ["git", "commit", "-m", "change"], "cwd": str(self.root)}
        result, _ = self.call("implementation", "execute", locations=[str(self.root)], raw=raw)
        self.assertEqual(result["outcome"]["optionId"], "allow")

    def test_outside_orchestrator_gh_execute_and_unknown_denied(self):
        outside = str(self.root.parent / "outside")
        for role, kind, locs, raw in [
            ("implementation", "read", [outside], None),
            ("orchestrator", "read", None, None),
            ("implementation", "execute", [str(self.root)], {"argv": ["gh", "pr", "create"], "cwd": str(self.root)}),
            ("implementation", "execute", [str(self.root)], {"argv": ["git", "push"], "cwd": str(self.root)}),
            ("implementation", "fetch", None, None),
            ("validation", "edit", None, None),
        ]:
            with self.subTest(role=role, kind=kind):
                result, decision = self.call(role, kind, locs, raw)
                self.assertEqual(result["outcome"]["optionId"], "deny")
                self.assertFalse(decision["allowed"])

    def test_missing_locations_dangerous_git_and_missing_option_cancel(self):
        policy = PermissionPolicy("implementation", self.root)
        for call in [
            {"kind": "read", "locations": []},
            {"kind": "execute", "locations": [], "rawInput": {"argv": ["git", "-C", "/tmp", "status"], "cwd": str(self.root)}},
            {"kind": "execute", "locations": [], "rawInput": {"argv": ["git", "add", "../secret"], "cwd": str(self.root)}},
        ]:
            self.assertFalse(policy.decide(call)[0])
        result, decision = self.call("implementation", "read", options=False)
        self.assertEqual(result["outcome"]["outcome"], "cancelled")
        self.assertEqual(decision["outcome"], "cancelled")


class AcpWireTests(unittest.TestCase):
    def setUp(self):
        self.fixture = make_fixture(self, install=False, with_app=False)
        self.agent = self.fixture.root / "agent.py"
        self.agent.write_text(AGENT_PROGRAM, encoding="utf-8")

    def client(self, mode="chunks", policy=None):
        env = dict(self.fixture.env)
        env["TEST_AGENT_MODE"] = mode
        transcript = self.fixture.root / f"{mode}.transcript"
        stderr = self.fixture.root / f"{mode}.stderr"
        client = AcpClient(
            ["python3", str(self.agent)], self.fixture.repo, env=env,
            transcript_path=transcript, stderr_path=stderr,
        )
        if policy is not None:
            client.on_permission = lambda params: policy.respond(params)[0]
        else:
            client.on_permission = lambda params: {"outcome": {"outcome": "selected", "optionId": "yes"}}
        client.start()
        return client, transcript

    def test_initialize_new_streaming_and_concurrent_permission_request(self):
        client, transcript = self.client("chunks", PermissionPolicy("validation", self.fixture.repo))
        self.addCleanup(client.close)
        init = client.initialize()
        self.assertEqual(init["protocolVersion"], 1)
        sid = client.session_new(self.fixture.repo)
        result = client.prompt(sid, "test", timeout=2)
        self.assertEqual(result.stop_reason, "end_turn")
        self.assertEqual(result.text, "first second")
        self.assertEqual(client.updates[0]["sessionUpdate"], "agent_thought_chunk")
        frames = [json.loads(line)["frame"] for line in transcript.read_text().splitlines()]
        self.assertFalse(frames[0]["params"]["clientCapabilities"]["fs"]["readTextFile"])
        self.assertNotIn("elicitation", frames[0]["params"]["clientCapabilities"])
        self.assertTrue(any(f.get("method") == "session/request_permission" for f in frames))
        self.assertEqual(stat.S_IMODE(transcript.stat().st_mode), 0o600)

    def test_unknown_server_request_gets_32601(self):
        client, transcript = self.client("unknown_request")
        self.addCleanup(client.close)
        client.initialize()
        sid = client.session_new(self.fixture.repo)
        self.assertEqual(client.prompt(sid, "test", timeout=2).stop_reason, "end_turn")
        self.assertIn('"code": -32601', transcript.read_text())

    def test_malformed_stdout_unknown_response_and_eof_fail_closed(self):
        for mode in ("malformed", "unknown_id", "eof"):
            with self.subTest(mode=mode):
                client, _ = self.client(mode)
                self.addCleanup(client.close)
                client.initialize()
                sid = client.session_new(self.fixture.repo)
                with self.assertRaises(ProtocolError):
                    client.prompt(sid, "test", timeout=2)

    def test_timeout_sends_cancel_and_kills_after_grace(self):
        client, transcript = self.client("timeout")
        self.addCleanup(client.close)
        client.initialize()
        sid = client.session_new(self.fixture.repo)
        result = client.prompt(sid, "test", timeout=0.15, cancel_grace_seconds=0.05)
        self.assertTrue(result.timed_out)
        self.assertEqual(result.stop_reason, "timeout")
        self.assertIn("session/cancel", transcript.read_text())

    def test_control_cancellation_applies_no_result(self):
        client, transcript = self.client("wait_cancel")
        self.addCleanup(client.close)
        client.initialize()
        sid = client.session_new(self.fixture.repo)
        result = client.prompt(sid, "wait", control_poll=lambda: "cancel", timeout=2, cancel_grace_seconds=0.2)
        self.assertTrue(result.cancelled)
        self.assertEqual(result.stop_reason, "cancelled")
        self.assertEqual(result.text, "")
        self.assertIn("session/cancel", transcript.read_text())


if __name__ == "__main__":
    unittest.main()
