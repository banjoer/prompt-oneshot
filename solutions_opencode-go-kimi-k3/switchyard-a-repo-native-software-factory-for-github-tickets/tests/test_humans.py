from __future__ import annotations

import io
import json
import unittest

from helpers import add_breakdown, add_ticket, dispatch_plan, make_fixture
from switchyard.engine.human import (
    apply_escalation,
    ask_question,
    cancel_run,
    cancel_ticket,
    handle_issue_comment,
    pause_factory,
    resume_factory,
)
from switchyard.engine.orchestrator import tick
from switchyard.engine.plans import static_validate_plan


class HumanTests(unittest.TestCase):
    def setUp(self):
        self.fixture = make_fixture(self)
        self.rt = self.fixture.runtime()
        add_ticket(self.rt)

    def comment(self, cid, body, login="dana"):
        return {"id": cid, "author": {"login": login}, "body": body, "createdAt": self.rt.now()}

    def test_managed_question_dedupes_and_only_relevant_reply_unblocks(self):
        question, status = ask_question(self.rt, 1, "Which currency table?")
        self.assertEqual(status, "opened")
        self.assertEqual(self.rt.db.get_ticket(1)["state"], "needs_human")
        state = self.fixture.read_gh()
        self.assertIn("switchyard:needs-human", state["issues"]["1"]["labels"])
        managed = next(iter(state["comments"].values()))
        self.assertIn("<!-- switchyard:question:", managed["body"])
        same, status = ask_question(self.rt, 1, "Which   currency table?")
        self.assertEqual(status, "reused")
        different, status = ask_question(self.rt, 1, "A different question?")
        self.assertEqual(status, "question_open")
        self.assertEqual(len(self.fixture.read_gh()["comments"]), 1)

        handle_issue_comment(self.rt, 1, self.comment(8001, "Use ISO 4217 without the prefix"))
        self.assertEqual(self.rt.db.get_ticket(1)["state"], "needs_human")
        handle_issue_comment(self.rt, 1, self.comment(int(managed["id"]), managed["body"], "switchyard-bot"))
        self.assertEqual(self.rt.db.get_ticket(1)["state"], "needs_human")
        # The operator intentionally uses the same login as gh; delivery id/marker, not login, decides authorship.
        handle_issue_comment(self.rt, 1, self.comment(9001, "/switchyard Use ISO 4217 codes.", "dana"))
        self.assertEqual(self.rt.db.get_ticket(1)["state"], "active")
        q = self.rt.db.list_questions(1)[0]
        self.assertEqual(q["state"], "answered")
        self.assertEqual(q["answer_comment_id"], "9001")
        labels = self.fixture.read_gh()["issues"]["1"]["labels"]
        self.assertIn("switchyard:working", labels)
        self.assertNotIn("switchyard:needs-human", labels)
        # Replaying the remote poll cannot answer or synthesize the event twice.
        handle_issue_comment(self.rt, 1, self.comment(9001, "/switchyard Use ISO 4217 codes.", "dana"))
        events = [e for e in self.rt.db.list_events(state=None) if e["dedupe_key"] == "human_reply:1:9001"]
        self.assertEqual(len(events), 1)

    def test_answer_enables_fresh_rebreakdown_version(self):
        add_breakdown(self.rt, ready=False, created_at="2026-01-14T09:00:00Z")
        ask_question(self.rt, 1, "Which approach?")
        self.assertEqual(static_validate_plan(self.rt, 1, dispatch_plan())[1], "breakdown_not_ready")
        handle_issue_comment(self.rt, 1, self.comment(9002, "/switchyard Use approach B"))
        ok, reason, detail = static_validate_plan(self.rt, 1, dispatch_plan())
        self.assertTrue(ok, detail)

    def test_park_resumes_on_any_relevant_reply_stop_requires_resume(self):
        for preference in ("park", "stop"):
            with self.subTest(preference=preference):
                fixture = make_fixture(self, answers={"escalation_preference": preference})
                rt = fixture.runtime()
                add_ticket(rt)
                self.assertEqual(apply_escalation(rt, 1, "incident-1", "budget exhausted"), preference)
                expected_state = "parked" if preference == "park" else "stopped"
                self.assertEqual(rt.db.get_ticket(1)["state"], expected_state)
                handle_issue_comment(rt, 1, self.comment(9100, "/switchyard here is more information"))
                if preference == "park":
                    self.assertEqual(rt.db.get_ticket(1)["state"], "active")
                else:
                    self.assertEqual(rt.db.get_ticket(1)["state"], "stopped")
                    handle_issue_comment(rt, 1, self.comment(9101, "/switchyard resume"))
                    self.assertEqual(rt.db.get_ticket(1)["state"], "active")

    def test_escalation_incident_is_applied_once(self):
        first = apply_escalation(self.rt, 1, "same-incident", "attempt budget exhausted")
        second = apply_escalation(self.rt, 1, "same-incident", "attempt budget exhausted")
        self.assertTrue(first.startswith("ask:"))
        self.assertEqual(second, "already_applied")
        with self.rt.db.read() as conn:
            count = conn.execute("SELECT COUNT(*) c FROM timeline WHERE dedupe_key='escalation:1:same-incident'").fetchone()["c"]
        self.assertEqual(count, 1)
        self.assertEqual(len(self.rt.db.list_questions(1, state="open")), 1)

    def test_cancel_ticket_cancels_pending_work_and_run_flag(self):
        from switchyard.engine.events import add_event
        add_event(self.rt, "manual:1:x", 1, "manual", "manual", {})
        with self.rt.db.tx() as conn:
            conn.execute("INSERT INTO wakeups(ticket,due_at,reason,plan_id,action_index,state) VALUES(1,?,?,?,0,'pending')", (self.rt.now(), "wait", "p1"))
            conn.execute(
                "INSERT INTO runs(id,plan_id,ticket,workstream_id,role,attempt,state,started_at) VALUES('run_cancel','p1',1,NULL,'implementation',1,'running',?)",
                (self.rt.now(),),
            )
        self.assertTrue(cancel_run(self.rt, "run_cancel", "operator"))
        self.assertTrue(self.rt.cancel_file("run_cancel").exists())
        cancel_ticket(self.rt, 1, "operator")
        self.assertEqual(self.rt.db.get_ticket(1)["state"], "cancelled")
        self.assertEqual(self.rt.db.list_events(1, state=None)[0]["state"], "cancelled")
        with self.rt.db.read() as conn:
            self.assertEqual(conn.execute("SELECT state FROM wakeups WHERE plan_id='p1'").fetchone()["state"], "cancelled")
        self.assertEqual(self.rt.cancel_flag(run_id="run_cancel", ticket=1), "cancel")

    def test_pause_stops_sync_until_resume(self):
        pause_factory(self.rt, "maintenance")
        calls_before = len(self.fixture.read_gh()["calls"])
        output = io.StringIO()
        rc = tick(self.fixture.repo, env=self.fixture.env, out=output, err=output)
        self.assertEqual(rc, 0)
        self.assertIn("paused", output.getvalue())
        self.assertEqual(len(self.fixture.read_gh()["calls"]), calls_before)
        self.assertTrue(resume_factory(self.rt))
        self.assertFalse(self.rt.is_paused())


if __name__ == "__main__":
    unittest.main()
