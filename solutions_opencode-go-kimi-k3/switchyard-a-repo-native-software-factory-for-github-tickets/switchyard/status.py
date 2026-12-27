"""Read-only status reporting (works without an install; exits 3 when invalid)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any

from .clock import Clock
from .config import verify_install


def _ro_connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    return conn


def collect_status(repo: Path, env: dict[str, str] | None = None) -> dict[str, Any]:
    repo = Path(repo).resolve()
    env = dict(os.environ if env is None else env)
    clock = Clock(env)
    status = verify_install(repo)
    out: dict[str, Any] = {
        "at": clock.now(),
        "install": {
            "valid": status.valid,
            "reason": status.reason,
            "generation_id": status.generation_id,
        },
        "pause": {"paused": (repo / ".factory" / "PAUSED").exists()},
        "config": None,
        "state_initialized": False,
        "tickets": [],
        "workstreams": [],
        "open_questions": [],
        "pending_events": [],
        "pending_wakeups": [],
        "leases": [],
        "running_runs": [],
        "recent_decisions": [],
        "budgets": None,
    }
    if status.valid and status.config is not None:
        cfg = status.config
        out["config"] = cfg
        out["budgets"] = cfg.get("budgets")
    db_path = repo / ".factory" / "state" / "switchyard.db"
    if not db_path.is_file():
        return out
    try:
        conn = _ro_connect(db_path)
    except sqlite3.Error as exc:
        out["state_error"] = str(exc)
        return out
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "tickets" not in tables:
            return out
        out["state_initialized"] = True
        out["tickets"] = [
            {
                "number": r["number"],
                "state": r["state"],
                "issue_rev": r["issue_rev"],
                "labels": json.loads(r["labels_json"] or "[]"),
                "cancel_requested": bool(r["cancel_requested"]),
                "updated_at": r["updated_at"],
            }
            for r in conn.execute("SELECT * FROM tickets ORDER BY number").fetchall()
        ]
        out["workstreams"] = [
            {
                "ticket": r["ticket"],
                "id": r["id"],
                "title": r["title"],
                "state": r["state"],
                "depends_on": json.loads(r["depends_on_json"] or "[]"),
                "branch": r["branch"],
                "base_sha": r["base_sha"],
                "candidate_sha": r["candidate_sha"],
                "pr_number": r["pr_number"],
                "impl_attempts": r["impl_attempts"],
                "validation_passed": r["validation_passed"],
                "review_verdict": r["review_verdict"],
            }
            for r in conn.execute("SELECT * FROM workstreams ORDER BY ticket, id").fetchall()
        ]
        out["open_questions"] = [
            {
                "id": r["id"],
                "ticket": r["ticket"],
                "body": r["body"],
                "asked_at": r["asked_at"],
            }
            for r in conn.execute("SELECT * FROM questions WHERE state='open' ORDER BY asked_at, id").fetchall()
        ]
        out["pending_events"] = [
            {
                "id": r["id"],
                "ticket": r["ticket"],
                "kind": r["kind"],
                "dedupe_key": r["dedupe_key"],
                "created_at": r["created_at"],
            }
            for r in conn.execute("SELECT * FROM events WHERE state='pending' ORDER BY id").fetchall()
        ]
        out["pending_wakeups"] = [
            {
                "id": r["id"],
                "ticket": r["ticket"],
                "due_at": r["due_at"],
                "state": r["state"],
                "plan_id": r["plan_id"],
                "reason": r["reason"],
            }
            for r in conn.execute("SELECT * FROM wakeups WHERE state='pending' ORDER BY due_at, id").fetchall()
        ]
        out["leases"] = [
            dict(r) for r in conn.execute("SELECT * FROM leases ORDER BY name").fetchall()
        ]
        out["running_runs"] = [
            {
                "id": r["id"],
                "ticket": r["ticket"],
                "workstream_id": r["workstream_id"],
                "role": r["role"],
                "state": r["state"],
                "started_at": r["started_at"],
            }
            for r in conn.execute("SELECT * FROM runs WHERE state IN ('running','cancel_requested') ORDER BY id").fetchall()
        ]
        out["recent_decisions"] = [
            {
                "at": r["at"],
                "ticket": r["ticket"],
                "kind": r["kind"],
                "summary": r["summary"],
            }
            for r in conn.execute("SELECT * FROM timeline ORDER BY id DESC LIMIT 15").fetchall()
        ]
    finally:
        conn.close()
    return out


def run_status(repo: Path, *, as_json: bool = False, env: dict[str, str] | None = None, out=None, err=None) -> int:
    out = out or sys.stdout
    err = err or sys.stderr
    data = collect_status(repo, env)
    if as_json:
        print(json.dumps(data, indent=2, sort_keys=True), file=out)
    else:
        inst = data["install"]
        if inst["valid"]:
            print(f"Install: valid generation {inst['generation_id']}", file=out)
        else:
            print(f"Install: INVALID ({inst['reason']}) — run switchyard kickoff", file=out)
        print(f"At: {data['at']}", file=out)
        print(f"Paused: {'yes' if data['pause']['paused'] else 'no'}", file=out)
        cfg = data.get("config")
        if cfg:
            print(
                f"Config: base_branch={cfg['base_branch']} trigger_label={cfg['trigger_label']} "
                f"reply_prefix={cfg['reply_prefix']} autonomy={cfg['autonomy_policy']} "
                f"escalation={cfg['escalation_preference']} merge_method={cfg.get('merge_method')}",
                file=out,
            )
            print(f"Budgets: {json.dumps(cfg.get('budgets', {}), sort_keys=True)}", file=out)
            print(f"Labels: {json.dumps(cfg.get('labels', {}), sort_keys=True)}", file=out)
            print(f"Protected paths: {cfg.get('protected_paths', [])}", file=out)
            print(f"Validation commands: {len(cfg.get('validation_commands', []))}", file=out)
        if data.get("state_initialized"):
            print(f"Tickets ({len(data['tickets'])}):", file=out)
            for t in data["tickets"]:
                print(f"  #{t['number']} state={t['state']} issue_rev={t['issue_rev']} labels={t['labels']}", file=out)
            print(f"Workstreams ({len(data['workstreams'])}):", file=out)
            for w in data["workstreams"]:
                print(
                    f"  #{w['ticket']}/{w['id']} state={w['state']} candidate={w['candidate_sha']} "
                    f"pr={w['pr_number']} deps={w['depends_on']}",
                    file=out,
                )
            print(f"Open questions ({len(data['open_questions'])}):", file=out)
            for q in data["open_questions"]:
                print(f"  {q['id']} ticket=#{q['ticket']} {q['body']}", file=out)
            print(f"Pending events ({len(data['pending_events'])}):", file=out)
            for e in data["pending_events"]:
                print(f"  {e['id']} ticket=#{e['ticket']} kind={e['kind']} {e['dedupe_key']}", file=out)
            print(f"Pending wakeups ({len(data['pending_wakeups'])}):", file=out)
            for w in data["pending_wakeups"]:
                print(f"  #{w['id']} ticket=#{w['ticket']} due={w['due_at']} reason={w['reason']}", file=out)
            print(f"Active leases ({len(data['leases'])}):", file=out)
            for l in data["leases"]:
                print(f"  {l['name']} owner={l['owner']} expires={l['expires_at']}", file=out)
            print(f"Running runs ({len(data['running_runs'])}):", file=out)
            for r in data["running_runs"]:
                print(f"  {r['id']} ticket=#{r['ticket']} {r['role']} {r['state']}", file=out)
            print("Recent decisions:", file=out)
            for d in data["recent_decisions"]:
                print(f"  {d['at']} [{d['kind']}] {d['summary']}", file=out)
        else:
            print("State: not initialized yet (no state database)", file=out)
    return 0 if data["install"]["valid"] else 3
