from __future__ import annotations

import json
import unittest

from helpers import add_ticket, make_fixture, write_json
from switchyard.engine.gates import (
    execute_validation_commands,
    validate_review_envelope_fields,
    validate_validation_envelope_fields,
)
from switchyard.engine.workers import execute_dispatch_batch
from switchyard.engine.worktrees import (
    create_gate_worktree,
    ensure_implementation_worktree,
    remove_gate_worktree,
    validate_and_create_workstreams,
    worktree_path,
)


def review_envelope(commit="a" * 40):
    return {
        "role": "code-review", "workstream_id": "main", "commit": commit,
        "verdict": "clean", "blocking_findings": [], "non_blocking_findings": [],
        "evidence": ["Read the diff and passing runtime log"], "required_action": None,
    }


def validation_envelope(commit="a" * 40):
    return {
        "role": "validation", "workstream_id": "main", "commit": commit,
        "verdict": "pass", "findings": [], "evidence": ["Read the diff"],
    }


class GateEnvelopeTests(unittest.TestCase):
    def test_validation_verdict_findings_and_evidence_semantics(self):
        env = validation_envelope()
        self.assertTrue(validate_validation_envelope_fields(env)[0])
        for mutate in (
            lambda e: e.update(verdict="fail"),
            lambda e: e.update(evidence=[]),
            lambda e: e.update(commit="short"),
            lambda e: e.update(extra=True),
            lambda e: e.update(findings=[{"severity": "blocking", "title": "x", "detail": "y"}]),
        ):
            candidate = validation_envelope()
            mutate(candidate)
            self.assertFalse(validate_validation_envelope_fields(candidate)[0], candidate)
        failed = validation_envelope()
        failed["verdict"] = "fail"
        failed["findings"] = [{"severity": "blocking", "title": "Failure", "detail": "Observed failure"}]
        self.assertTrue(validate_validation_envelope_fields(failed)[0])

    def test_clean_and_changes_requested_review_contradictions(self):
        clean = review_envelope()
        self.assertTrue(validate_review_envelope_fields(clean)[0])
        for mutate in (
            lambda e: e.update(blocking_findings=[{"title": "x", "detail": "y"}]),
            lambda e: e.update(required_action="change"),
            lambda e: e.update(evidence=[]),
            lambda e: e.update(verdict="changes_requested"),
        ):
            candidate = review_envelope()
            mutate(candidate)
            self.assertFalse(validate_review_envelope_fields(candidate)[0], candidate)
        changes = review_envelope()
        changes["verdict"] = "changes_requested"
        changes["blocking_findings"] = [{"title": "Bug", "detail": "Must fix", "file": "a.py", "line": 2}]
        changes["required_action"] = "Fix it"
        self.assertTrue(validate_review_envelope_fields(changes)[0])


class GateIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = make_fixture(self)
        self.rt = self.fixture.runtime()
        add_ticket(self.rt)
        ok, error, _ = validate_and_create_workstreams(self.rt, 1, [{
            "id": "main", "title": "Main", "summary": "Main", "depends_on": [], "acceptance_criteria": ["x"],
        }])
        self.assertTrue(ok, error)
        ws = dict(self.rt.db.get_workstream(1, "main"))
        ok, error = ensure_implementation_worktree(self.rt, 1, ws)
        self.assertTrue(ok, error)
        self.ws = dict(self.rt.db.get_workstream(1, "main"))
        self.root = worktree_path(self.rt, self.ws)
        (self.root / "feature.txt").write_text("feature\n", encoding="utf-8")
        self.fixture.git("add", "feature.txt", cwd=self.root)
        self.fixture.git("commit", "-m", "candidate", cwd=self.root)
        self.sha = self.fixture.git("rev-parse", "HEAD", cwd=self.root).stdout.strip()
        with self.rt.db.tx() as conn:
            conn.execute("UPDATE workstreams SET candidate_sha=?,state='commit_ready' WHERE ticket=1 AND id='main'", (self.sha,))

    def test_runtime_commands_run_in_detached_worktree_at_exact_sha(self):
        self.rt.cfg["validation_commands"] = [{
            "name": "observe-head", "timeout_seconds": 10,
            "argv": ["python3", "-c", "import subprocess; print(subprocess.check_output(['git','rev-parse','HEAD'], text=True).strip())"],
        }]
        gate = create_gate_worktree(self.rt, 1, "main", self.sha, "validation")
        self.addCleanup(remove_gate_worktree, self.rt, gate)
        meta, outputs, all_ok, aborted = execute_validation_commands(self.rt, 1, "main", self.sha, gate)
        self.assertTrue(all_ok)
        self.assertIsNone(aborted)
        self.assertEqual(outputs[0]["stdout"].strip(), self.sha)
        self.assertNotEqual(gate, self.root)
        self.assertTrue((gate / ".git").is_file())
        self.assertEqual(meta[0]["exit_code"], 0)
        self.assertEqual(len(meta[0]["stdout_sha256"]), 64)

    def test_failing_runtime_command_overrides_worker_pass(self):
        scenario = {
            "validation": {"1/main": [dict(validation_envelope("$CANDIDATE"))]},
        }
        write_json(self.fixture.scenario_path, scenario)
        self.rt.cfg["validation_commands"] = [{
            "name": "intentional-failure", "timeout_seconds": 10,
            "argv": ["python3", "-c", "import sys; print('authoritative failure'); sys.exit(1)"],
        }]
        execute_dispatch_batch(self.rt, "plan_contradiction", 1, [{
            "action": "dispatch", "role": "validation", "workstream_id": "main", "reason": "test",
        }])
        ws = self.rt.db.get_workstream(1, "main")
        self.assertEqual(ws["state"], "validation_failed")
        self.assertEqual(ws["validation_passed"], 0)
        runs = self.rt.db.list_runs()
        self.assertEqual(runs[-1]["state"], "rejected")
        self.assertEqual(runs[-1]["error"], "contradictory_validation")
        gates = self.rt.db.list_gates(1, "main")
        self.assertEqual(len(gates), 1)
        self.assertEqual(gates[0]["passed"], 0)
        self.assertEqual(gates[0]["reason"], "contradictory_validation")
        self.assertIn("authoritative failure", gates[0]["output_json"])

    def test_worker_fail_fails_gate_even_when_commands_pass(self):
        env = validation_envelope("$CANDIDATE")
        env["verdict"] = "fail"
        env["findings"] = [{"severity": "blocking", "title": "Worker failure", "detail": "Found a defect"}]
        write_json(self.fixture.scenario_path, {"validation": {"1/main": [env]}})
        self.rt.cfg["validation_commands"] = [{
            "name": "passing-command", "timeout_seconds": 10,
            "argv": ["python3", "-c", "print('runtime pass')"],
        }]
        execute_dispatch_batch(self.rt, "plan_worker_fail", 1, [{
            "action": "dispatch", "role": "validation", "workstream_id": "main", "reason": "test",
        }])
        self.assertEqual(self.rt.db.get_workstream(1, "main")["state"], "validation_failed")
        gate = self.rt.db.list_gates(1, "main")[-1]
        self.assertEqual(gate["verdict"], "fail")
        self.assertEqual(gate["passed"], 0)

    def test_stale_validation_commit_is_rejected_without_pass(self):
        env = validation_envelope("b" * 40)
        write_json(self.fixture.scenario_path, {"validation": {"1/main": [env]}})
        self.rt.cfg["validation_commands"] = [{
            "name": "passing-command", "timeout_seconds": 10,
            "argv": ["python3", "-c", "print('runtime pass')"],
        }]
        execute_dispatch_batch(self.rt, "plan_stale", 1, [{
            "action": "dispatch", "role": "validation", "workstream_id": "main", "reason": "test",
        }])
        self.assertEqual(self.rt.db.get_workstream(1, "main")["state"], "commit_ready")
        run = self.rt.db.list_runs()[-1]
        self.assertEqual(run["state"], "rejected")
        self.assertEqual(run["error"], "stale_commit")
        self.assertEqual(self.rt.db.list_gates(1, "main")[-1]["reason"], "stale_commit")


if __name__ == "__main__":
    unittest.main()
