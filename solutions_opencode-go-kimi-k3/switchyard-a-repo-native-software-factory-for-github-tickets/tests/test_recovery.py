from __future__ import annotations

import json
import os
import stat
import unittest

from helpers import add_ticket, add_workstream, make_fixture
from switchyard.engine.recover import recover
from switchyard.engine.templates import render_status_comment
from switchyard.engine.worktrees import create_gate_worktree, worktree_path


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.fixture = make_fixture(self)
        self.rt = self.fixture.runtime()
        add_ticket(self.rt)

    def test_orphan_run_plan_lease_and_internal_event_recovered_once(self):
        now = self.rt.now()
        with self.rt.db.tx() as conn:
            conn.execute(
                "INSERT INTO plans(id,ticket,event_ids_json,digest_json,raw_output,plan_json,status,created_at,updated_at) VALUES('plan_crash',1,'[]','{}','','{}','executing',?,?)",
                (now, now),
            )
            conn.execute(
                "INSERT INTO runs(id,plan_id,ticket,role,attempt,state,started_at) VALUES('run_crash','plan_crash',1,'ticket-breakdown',1,'running',?)",
                (now,),
            )
            conn.execute(
                "INSERT INTO leases(name,owner,acquired_at,expires_at) VALUES('stale','pid:99999999:no-host',?,'2026-01-14T09:00:00Z')",
                (now,),
            )
        report1 = recover(self.rt)
        self.assertGreaterEqual(report1["runs_abandoned"], 1)
        self.assertGreaterEqual(report1["plans_interrupted"], 1)
        self.assertGreaterEqual(report1["leases_reclaimed"], 1)
        self.assertEqual(self.rt.db.list_runs()[-1]["state"], "abandoned")
        self.assertEqual(self.rt.db.list_plans(1)[0]["status"], "interrupted")
        events = [e for e in self.rt.db.list_events(state=None) if e["dedupe_key"] == "plan_interrupted:plan_crash"]
        self.assertEqual(len(events), 1)
        worker_events = [e for e in self.rt.db.list_events(state=None) if e["dedupe_key"] == "worker:run_crash"]
        self.assertEqual(len(worker_events), 1)
        report2 = recover(self.rt)
        self.assertEqual(report2["plans_interrupted"], 0)
        self.assertEqual(report2["events_resynthesised"], 0)
        self.assertEqual(len([e for e in self.rt.db.list_events(state=None) if e["dedupe_key"] == "plan_interrupted:plan_crash"]), 1)

    def test_transient_states_and_orphan_gate_cleaned_but_persistent_kept(self):
        add_workstream(self.rt, state="validating", base_sha=self.fixture.git("rev-parse", "HEAD").stdout.strip(), candidate_sha=self.fixture.git("rev-parse", "HEAD").stdout.strip())
        with self.rt.db.tx() as conn:
            conn.execute("UPDATE workstreams SET prev_state='commit_ready' WHERE ticket=1 AND id='main'")
        sha = self.fixture.git("rev-parse", "HEAD").stdout.strip()
        gate = create_gate_worktree(self.rt, 1, "main", sha, "validation")
        self.assertTrue(gate.exists())
        persistent = self.fixture.repo / ".factory" / "worktrees" / "ticket-1" / "main"
        persistent.mkdir(parents=True)
        (persistent / "keep.txt").write_text("keep", encoding="utf-8")
        report = recover(self.rt)
        self.assertFalse(gate.exists())
        self.assertEqual(self.rt.db.get_workstream(1, "main")["state"], "commit_ready")
        self.assertTrue((persistent / "keep.txt").exists())

    def test_pending_comment_delivery_reconciled_by_marker_and_hash(self):
        body = render_status_comment(self.rt, "Recovered delivery", "ticket-1:recover")
        state = self.fixture.read_gh()
        state["comments"]["9000"] = {
            "id": 9000, "issue": 1, "author": {"login": "switchyard-bot"},
            "body": body, "createdAt": self.rt.now(),
        }
        self.fixture.write_gh(state)
        now = self.rt.now()
        import hashlib
        with self.rt.db.tx() as conn:
            conn.execute(
                "INSERT INTO deliveries(idempotency_key,kind,ticket,target,body_sha,state,attempts,created_at,updated_at) VALUES(?,?,?,?,?,'pending',1,?,?)",
                ("status:ticket-1:recover", "status-comment", 1, "issue:1", hashlib.sha256(body.encode()).hexdigest(), now, now),
            )
        report = recover(self.rt)
        self.assertEqual(report["deliveries_reconciled"], 1)
        with self.rt.db.read() as conn:
            row = conn.execute("SELECT * FROM deliveries WHERE idempotency_key='status:ticket-1:recover'").fetchone()
        self.assertEqual(row["state"], "posted")
        self.assertEqual(row["remote_id"], "9000")

    def test_database_wal_foreign_keys_and_permissions(self):
        with self.rt.db.read() as conn:
            self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0].lower(), "wal")
            self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(stat.S_IMODE(self.rt.db.path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.rt.db.state_dir.stat().st_mode), 0o700)


if __name__ == "__main__":
    unittest.main()
