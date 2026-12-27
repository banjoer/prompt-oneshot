from __future__ import annotations

import json
import unittest

from helpers import add_ticket, add_workstream, make_fixture
from switchyard.engine.gates import record_gate
from switchyard.engine.merge import check_finish_state, handle_request_merge


class MergePolicyTests(unittest.TestCase):
    def setUp(self):
        self.fixture = make_fixture(self)
        self.rt = self.fixture.runtime()
        add_ticket(self.rt)
        self.base = self.fixture.git("rev-parse", "HEAD").stdout.strip()
        (self.fixture.repo / "feature.txt").write_text("feature\n", encoding="utf-8")
        self.fixture.git("add", "feature.txt")
        self.fixture.git("commit", "-m", "Candidate")
        self.candidate = self.fixture.git("rev-parse", "HEAD").stdout.strip()
        add_workstream(
            self.rt, state="review_clean", base_sha=self.base, candidate_sha=self.candidate, pr_number=501,
        )
        with self.rt.db.tx() as conn:
            conn.execute(
                "UPDATE workstreams SET validation_sha=?,validation_passed=1,review_sha=?,review_verdict='clean' WHERE ticket=1 AND id='main'",
                (self.candidate, self.candidate),
            )
        state = self.fixture.read_gh()
        state["pulls"]["501"] = {
            "number": 501, "state": "OPEN", "merged": False, "closed": False,
            "headRefName": "factory/ticket-1/main", "headRefOid": self.candidate,
            "baseRefName": "main", "mergeable": "MERGEABLE", "title": "Candidate", "body": "body",
        }
        state["reviews"]["501"] = []
        self.fixture.write_gh(state)

    def action(self, expected=None):
        action = {"action": "request_merge", "workstream_id": "main", "reason": "All gates are green."}
        if expected is not None:
            action["expected_commit"] = expected
        return action

    def satisfy_gates(self):
        record_gate(
            self.rt, ticket=1, workstream_id="main", kind="validation", commit_sha=self.candidate,
            passed=True, verdict="pass", reason=None,
            commands=[{"name": "checks", "exit_code": 0, "timed_out": False}], output={"evidence": ["runtime"]},
        )
        record_gate(
            self.rt, ticket=1, workstream_id="main", kind="review", commit_sha=self.candidate,
            passed=True, verdict="clean", reason=None, commands=[], output={"blocking_findings": [], "evidence": ["diff"]},
        )

    def test_human_only_always_refuses_even_with_gates(self):
        self.satisfy_gates()
        self.rt.cfg["autonomy_policy"] = "human-only"
        result = handle_request_merge(self.rt, 1, self.action(), "plan_human")
        self.assertEqual(result["result"], "refused")
        self.assertEqual(result["reason"], "policy_human_only")
        self.assertEqual(self.fixture.read_gh()["pulls"]["501"]["state"], "OPEN")
        self.assertEqual(self.rt.db.get_workstream(1, "main")["state"], "review_clean")

    def test_before_gates_and_stale_expected_commit_refused(self):
        result = handle_request_merge(self.rt, 1, self.action(), "plan_early")
        self.assertEqual(result["reason"], "gates_not_satisfied")
        result = handle_request_merge(self.rt, 1, self.action("b" * 40), "plan_stale")
        self.assertEqual(result["reason"], "stale_commit")
        self.assertFalse(any(c["argv"][:2] == ["pr", "merge"] for c in self.fixture.read_gh()["calls"]))

    def test_gated_auto_merges_exact_head_with_no_branch_deletion(self):
        self.satisfy_gates()
        result = handle_request_merge(self.rt, 1, self.action(self.candidate), "plan_allowed")
        self.assertEqual(result["result"], "merged", result)
        self.assertTrue(result["merge_commit"])
        self.assertEqual(self.rt.db.get_workstream(1, "main")["state"], "merged")
        state = self.fixture.read_gh()
        self.assertEqual(state["pulls"]["501"]["state"], "MERGED")
        merge_calls = [c["argv"] for c in state["calls"] if c["argv"][:2] == ["pr", "merge"]]
        self.assertEqual(len(merge_calls), 1)
        self.assertIn("--match-head-commit", merge_calls[0])
        self.assertIn(self.candidate, merge_calls[0])
        self.assertNotIn("--delete-branch", merge_calls[0])

    def test_moved_pr_head_and_non_mergeable_pr_refused(self):
        self.satisfy_gates()
        state = self.fixture.read_gh()
        state["pulls"]["501"]["headRefOid"] = "c" * 40
        self.fixture.write_gh(state)
        result = handle_request_merge(self.rt, 1, self.action(), "plan_moved")
        self.assertEqual(result["reason"], "pr_not_ready")
        state = self.fixture.read_gh()
        state["pulls"]["501"]["headRefOid"] = self.candidate
        state["pulls"]["501"]["mergeable"] = "CONFLICTING"
        self.fixture.write_gh(state)
        result = handle_request_merge(self.rt, 1, self.action(), "plan_conflict")
        self.assertEqual(result["reason"], "pr_not_ready")
        self.assertFalse(any(c["argv"][:2] == ["pr", "merge"] for c in self.fixture.read_gh()["calls"]))

    def test_open_question_and_pause_refuse_merge(self):
        self.satisfy_gates()
        now = self.rt.now()
        with self.rt.db.tx() as conn:
            conn.execute(
                "INSERT INTO questions(id,ticket,body,comment_key,state,asked_at) VALUES('q1',1,'Question?','key','open',?)",
                (now,),
            )
        result = handle_request_merge(self.rt, 1, self.action(), "plan_question")
        self.assertEqual(result["reason"], "ticket_blocked")
        with self.rt.db.tx() as conn:
            conn.execute("UPDATE questions SET state='answered' WHERE id='q1'")
        (self.fixture.repo / ".factory" / "PAUSED").write_text("{}", encoding="utf-8")
        result = handle_request_merge(self.rt, 1, self.action(), "plan_paused")
        self.assertEqual(result["reason"], "ticket_blocked")

    def test_finish_contradictions_are_detected(self):
        ok, _ = check_finish_state(self.rt, 1, "complete")
        self.assertFalse(ok)
        with self.rt.db.tx() as conn:
            conn.execute("UPDATE workstreams SET state='merged' WHERE ticket=1 AND id='main'")
        ok, why = check_finish_state(self.rt, 1, "complete")
        self.assertTrue(ok, why)
        ok, _ = check_finish_state(self.rt, 1, "pr_ready")
        self.assertFalse(ok)  # the only PR is already merged, not open


if __name__ == "__main__":
    unittest.main()
