from __future__ import annotations

import io
import json
import unittest

from helpers import add_breakdown, add_ticket, add_workstream, dispatch_plan, make_fixture, noop_plan, write_json
from switchyard.engine.events import add_event, pending_events
from switchyard.engine.orchestrator import process_ticket_plan, tick
from switchyard.engine.plans import PlanFormatError, extract_plan_block, static_validate_plan


class PlanGrammarTests(unittest.TestCase):
    def setUp(self):
        self.fixture = make_fixture(self)
        self.rt = self.fixture.runtime()
        add_ticket(self.rt)

    def assertReject(self, plan, reason=None):
        ok, actual, detail = static_validate_plan(self.rt, 1, plan)
        self.assertFalse(ok, detail)
        if reason:
            self.assertEqual(actual, reason, detail)

    def test_plan_block_exactly_once_and_valid_json(self):
        plan, raw = extract_plan_block("prose\n```switchyard-plan\n" + json.dumps(noop_plan()) + "\n```")
        self.assertEqual(plan["summary"], noop_plan()["summary"])
        for text in (
            "no block",
            "```switchyard-plan\n{}\n```\n```switchyard-plan\n{}\n```",
            "```switchyard-plan\nnot-json\n```",
        ):
            with self.subTest(text=text), self.assertRaises(PlanFormatError):
                extract_plan_block(text)

    def test_top_level_unknown_fields_empty_actions_and_action_limit(self):
        self.assertReject({"summary": "x", "actions": [], "override": True}, "unknown_field")
        self.assertReject({"summary": "x", "actions": []}, "max_plan_actions")
        actions = [{"action": "comment", "summary": "x", "reason": "r"}] * 17
        self.assertReject({"summary": "x", "actions": actions}, "max_plan_actions")
        self.assertReject({"summary": "", "actions": [{"action": "noop", "reason": "r"}]}, "invalid_summary")

    def test_roles_scoping_extra_fields_and_mixing_rejected(self):
        self.assertReject(dispatch_plan("unknown"), "bad_role")
        self.assertReject(dispatch_plan("implementation"), "missing_workstream")
        self.assertReject(dispatch_plan("ticket-breakdown", "main"), "unscoped_workstream")
        action = {"action": "dispatch", "role": "ticket-breakdown", "reason": "r", "admin": True}
        self.assertReject(dispatch_plan(actions=[action]), "unknown_field")
        actions = [
            {"action": "dispatch", "role": "ticket-breakdown", "reason": "r"},
            {"action": "noop", "reason": "r"},
        ]
        self.assertReject(dispatch_plan(actions=actions), "terminal_not_only")

    def test_dispatch_and_effects_cannot_mix_and_terminal_rules(self):
        actions = [
            {"action": "comment", "summary": "s", "reason": "r"},
            {"action": "dispatch", "role": "ticket-breakdown", "reason": "r"},
        ]
        self.assertReject(dispatch_plan(actions=actions), "mixed_plan")
        self.assertReject({"summary": "x", "actions": [
            {"action": "comment", "summary": "s", "reason": "r"},
            {"action": "noop", "reason": "r"},
        ]}, "terminal_not_only")
        ok, reason, detail = static_validate_plan(self.rt, 1, noop_plan())
        self.assertTrue(ok, detail)

    def test_managed_label_grammar_and_override_rejection(self):
        base = {"action": "label", "add": ["working"], "remove": ["needs_human"], "reason": "resume"}
        ok, reason, detail = static_validate_plan(self.rt, 1, {"summary": "labels", "actions": [base]})
        self.assertTrue(ok, detail)
        for changes, expected in [
            ({"add": ["admin"]}, "unmanaged_label"),
            ({"add": [], "remove": []}, "invalid_action"),
            ({"remove": ["working"]}, "invalid_action"),
            ({"override": True}, "unknown_field"),
        ]:
            action = dict(base)
            action.update(changes)
            self.assertReject({"summary": "labels", "actions": [action]}, expected)
        merge = {"action": "request_merge", "workstream_id": "main", "expected_commit": "a" * 40, "force": True, "reason": "r"}
        self.assertReject({"summary": "merge", "actions": [merge]}, "unknown_field")

    def test_wait_ask_comment_shapes(self):
        invalid = [
            {"action": "wait", "until": {"kind": "timer", "after_seconds": 0}, "reason": "r"},
            {"action": "wait", "until": {"kind": "human", "after_seconds": 2}, "reason": "r"},
            {"action": "ask_human", "question": "", "reason": "r"},
            {"action": "comment", "summary": "x" * 2001, "reason": "r"},
        ]
        for action in invalid:
            self.assertReject({"summary": "effects", "actions": [action]})


class PlanStateTests(unittest.TestCase):
    def setUp(self):
        self.fixture = make_fixture(self)
        self.rt = self.fixture.runtime()
        add_ticket(self.rt)

    def test_breakdown_readiness_and_rebreakdown_requires_relevant_reply(self):
        ok, reason, detail = static_validate_plan(self.rt, 1, dispatch_plan())
        self.assertTrue(ok, detail)
        add_breakdown(self.rt, ready=False, created_at="2026-01-14T09:00:00Z")
        ok, reason, _ = static_validate_plan(self.rt, 1, dispatch_plan())
        self.assertFalse(ok)
        self.assertEqual(reason, "breakdown_not_ready")
        add_event(self.rt, "human_reply:1:9001", 1, "github", "human_reply", {"text": "Use approach A"})
        ok, reason, detail = static_validate_plan(self.rt, 1, dispatch_plan())
        self.assertTrue(ok, detail)
        add_breakdown(self.rt, ready=True, version=2)
        ok, reason, _ = static_validate_plan(self.rt, 1, dispatch_plan())
        self.assertFalse(ok)

    def test_workstream_plan_preconditions_and_existing_workstreams(self):
        ok, reason, _ = static_validate_plan(self.rt, 1, dispatch_plan("workstream-plan"))
        self.assertEqual(reason, "breakdown_not_ready")
        add_breakdown(self.rt)
        ok, reason, detail = static_validate_plan(self.rt, 1, dispatch_plan("workstream-plan"))
        self.assertTrue(ok, detail)
        add_workstream(self.rt)
        ok, reason, _ = static_validate_plan(self.rt, 1, dispatch_plan("workstream-plan"))
        self.assertEqual(reason, "workstreams_exist")

    def test_role_state_machine_transient_and_unknown_workstream(self):
        add_workstream(self.rt, state="planned")
        ok, _, detail = static_validate_plan(self.rt, 1, dispatch_plan("implementation", "main"))
        self.assertTrue(ok, detail)
        for role in ("validation", "code-review"):
            ok, reason, _ = static_validate_plan(self.rt, 1, dispatch_plan(role, "main"))
            self.assertEqual(reason, "wrong_state")
        for state in ("implementing", "validating", "reviewing"):
            with self.rt.db.tx() as conn:
                conn.execute("UPDATE workstreams SET state=? WHERE ticket=1 AND id='main'", (state,))
            ok, reason, _ = static_validate_plan(self.rt, 1, dispatch_plan("implementation", "main"))
            self.assertEqual(reason, "wrong_state")
        ok, reason, _ = static_validate_plan(self.rt, 1, dispatch_plan("implementation", "missing"))
        self.assertEqual(reason, "unknown_workstream")

    def test_review_requires_same_sha_passing_validation(self):
        add_workstream(self.rt, state="validated", candidate_sha="a" * 40)
        ok, reason, _ = static_validate_plan(self.rt, 1, dispatch_plan("code-review", "main"))
        self.assertEqual(reason, "gates_not_satisfied")
        with self.rt.db.tx() as conn:
            conn.execute("UPDATE workstreams SET validation_sha=?,validation_passed=1 WHERE ticket=1 AND id='main'", ("a" * 40,))
        ok, reason, detail = static_validate_plan(self.rt, 1, dispatch_plan("code-review", "main"))
        self.assertTrue(ok, detail)

    def test_dependency_ordering_duplicate_and_permanent_closed_block(self):
        add_workstream(self.rt, wsid="base", state="planned")
        add_workstream(self.rt, wsid="dependent", state="planned", depends_on=["base"])
        plan = dispatch_plan("implementation", "dependent")
        ok, reason, _ = static_validate_plan(self.rt, 1, plan)
        self.assertEqual(reason, "dependency_blocked")
        with self.rt.db.tx() as conn:
            conn.execute("UPDATE workstreams SET state='merged' WHERE ticket=1 AND id='base'")
        ok, reason, detail = static_validate_plan(self.rt, 1, plan)
        self.assertTrue(ok, detail)
        with self.rt.db.tx() as conn:
            conn.execute("UPDATE workstreams SET state='closed' WHERE ticket=1 AND id='base'")
        self.assertEqual(static_validate_plan(self.rt, 1, plan)[1], "dependency_blocked")
        with self.rt.db.tx() as conn:
            conn.execute("UPDATE workstreams SET state='merged' WHERE ticket=1 AND id='base'")
        actions = [
            {"action": "dispatch", "role": "implementation", "workstream_id": "base", "reason": "r"},
            {"action": "dispatch", "role": "implementation", "workstream_id": "base", "reason": "r"},
        ]
        # A merged workstream is not implementation-dispatchable; use a fresh planned
        # workstream to isolate duplicate detection from dependency/state validation.
        with self.rt.db.tx() as conn:
            conn.execute("UPDATE workstreams SET state='planned' WHERE ticket=1 AND id='base'")
        self.assertEqual(static_validate_plan(self.rt, 1, dispatch_plan(actions=actions))[1], "duplicate_workstream")

    def test_capacity_budgets_and_duplicate_workstreams(self):
        for wsid in ("one", "two", "three"):
            add_workstream(self.rt, wsid=wsid, state="planned")
        actions = [
            {"action": "dispatch", "role": "implementation", "workstream_id": wsid, "reason": "r"}
            for wsid in ("one", "two", "three")
        ]
        self.assertEqual(static_validate_plan(self.rt, 1, dispatch_plan(actions=actions))[1], "capacity_exceeded")
        actions = actions[:1] * 2
        self.assertEqual(static_validate_plan(self.rt, 1, dispatch_plan(actions=actions))[1], "duplicate_workstream")
        with self.rt.db.tx() as conn:
            conn.execute("UPDATE workstreams SET impl_attempts=3 WHERE ticket=1 AND id='one'")
        self.assertEqual(static_validate_plan(self.rt, 1, dispatch_plan("implementation", "one"))[1], "budget_exhausted")


class NoInventedWorkTests(unittest.TestCase):
    def test_noop_and_malformed_plan_start_no_worker(self):
        for entry, expected_status in [({"__raw_output__": "not a plan"}, "rejected"), (noop_plan(), "completed")]:
            with self.subTest(expected=expected_status):
                scenario = {"orchestrator": {"1": [entry]}}
                fixture = make_fixture(self, scenario=scenario)
                rt = fixture.runtime()
                add_ticket(rt)
                event_id, _ = add_event(rt, "manual:1:test", 1, "manual", "manual", {})
                status = process_ticket_plan(rt, 1, pending_events(rt, 1))
                self.assertEqual(status, expected_status)
                self.assertEqual(rt.db.list_runs(), [])
                plans = rt.db.list_plans(1)
                self.assertEqual(len(plans), 1)
                self.assertEqual(plans[0]["status"], expected_status)


class SyncDedupeTests(unittest.TestCase):
    def test_replayed_poll_and_manual_request_id_produce_one_plan(self):
        fixture = make_fixture(self, scenario={"orchestrator": {"1": [noop_plan()]}})
        rt = fixture.runtime()
        for _ in range(2):
            output = io.StringIO()
            rc = tick(
                fixture.repo, env=fixture.env, manual_ticket=1, manual_request_id="replayed-request",
                out=output, err=output,
            )
            self.assertEqual(rc, 0, output.getvalue())
        self.assertEqual(len(rt.db.list_plans(1)), 1)
        events = rt.db.list_events(1, state=None)
        keys = [event["dedupe_key"] for event in events]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(keys.count("manual:1:replayed-request"), 1)
        self.assertEqual(keys.count("issue_new:1:factory:ready"), 1)
        self.assertEqual(len(rt.db.list_runs()), 0)


if __name__ == "__main__":
    unittest.main()
