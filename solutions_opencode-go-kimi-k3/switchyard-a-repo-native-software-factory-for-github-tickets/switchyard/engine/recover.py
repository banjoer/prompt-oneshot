"""Crash recovery: leases, abandoned runs, interrupted plans, worktrees and deliveries."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from ..ids import sha256_hex
from ..locks import lease_live
from .context import Runtime
from .events import add_plan_interrupted, add_worker_event


def _marker_for_delivery(key: str, kind: str) -> tuple[str, str] | None:
    if kind in ("breakdown-comment",) and key.startswith("breakdown:"):
        return "breakdown", key[len("breakdown:") :]
    if kind == "human-question" and key.startswith("question:"):
        return "question", key[len("question:") :]
    if kind == "status-comment" and key.startswith("status:"):
        return "status", key[len("status:") :]
    if kind == "review" and key.startswith("review:"):
        rest = key[len("review:") :]
        parts = rest.split(":")
        if len(parts) == 3:
            return "review", f"ticket-{parts[0]}:{parts[1]}:{parts[2]}"
    if kind == "pr" and key.startswith("pr:"):
        parts = key[len("pr:") :].split(":")
        if len(parts) == 2:
            return "pr", f"ticket-{parts[0]}:{parts[1]}"
    return None


def recover(rt: Runtime) -> dict[str, Any]:
    report: dict[str, Any] = {
        "leases_reclaimed": 0,
        "runs_abandoned": 0,
        "plans_interrupted": 0,
        "states_reset": 0,
        "gate_worktrees_removed": 0,
        "deliveries_reconciled": 0,
        "events_resynthesised": 0,
    }
    now = rt.now()

    # 1. Reclaim leases without a live owner or expired.
    with rt.db.tx() as conn:
        rows = list(conn.execute("SELECT * FROM leases").fetchall())
        for row in rows:
            if not lease_live(row, rt.clock):
                conn.execute("DELETE FROM leases WHERE name=? AND owner=?", (row["name"], row["owner"]))
                report["leases_reclaimed"] += 1
        live_lease_names = {r["name"] for r in conn.execute("SELECT name FROM leases").fetchall()}

    # 2. Abandon running runs that have no live lease.
    with rt.db.tx() as conn:
        run_rows = list(conn.execute("SELECT * FROM runs WHERE state IN ('running','cancel_requested') ORDER BY started_at, id").fetchall())
    for run in run_rows:
        lease_name = f"run:{run['id']}"
        if lease_name in live_lease_names:
            continue
        cancel_requested = run["state"] == "cancel_requested" or rt.cancel_file(run["id"]).exists()
        new_state = "cancelled" if cancel_requested else "abandoned"
        with rt.db.tx() as conn:
            conn.execute(
                "UPDATE runs SET state=?, error=COALESCE(error, ?), ended_at=? WHERE id=? AND state IN ('running','cancel_requested')",
                (new_state, new_state, now, run["id"]),
            )
        report["runs_abandoned"] += 1
        rt.log(run["ticket"], "run_recovered", f"run {run['id']} marked {new_state}", {"run": run["id"], "state": new_state})

    # 3. Interrupted executing plans and plan_interrupted events.
    with rt.db.tx() as conn:
        plan_rows = list(conn.execute("SELECT * FROM plans WHERE status='executing' ORDER BY created_at, id").fetchall())
        for plan in plan_rows:
            conn.execute("UPDATE plans SET status='interrupted', reason=COALESCE(reason,'interrupted'), updated_at=? WHERE id=?", (now, plan["id"]))
    for plan in plan_rows:
        _eid, created = add_plan_interrupted(rt, plan["id"], plan["ticket"], "interrupted")
        report["plans_interrupted"] += 1
        rt.log(plan["ticket"], "plan_interrupted", f"plan {plan['id']} interrupted by recovery", {"plan": plan["id"]})

    # 4. Reset transient workstream states.
    with rt.db.tx() as conn:
        ws_rows = list(conn.execute("SELECT * FROM workstreams WHERE state IN ('implementing','validating','reviewing')").fetchall())
        for ws in ws_rows:
            state = ws["state"]
            if state == "implementing":
                target = ws["prev_state"] or "planned"
            elif state == "validating":
                target = "commit_ready"
            else:  # reviewing
                passed = False
                if ws["candidate_sha"]:
                    if ws["validation_sha"] == ws["candidate_sha"] and ws["validation_passed"] == 1:
                        passed = True
                    else:
                        g = conn.execute(
                            "SELECT 1 FROM gates WHERE ticket=? AND workstream_id=? AND kind='validation' "
                            "AND commit_sha=? AND passed=1 AND verdict='pass' LIMIT 1",
                            (ws["ticket"], ws["id"], ws["candidate_sha"]),
                        ).fetchone()
                        passed = g is not None
                target = "validated" if passed else "commit_ready"
            conn.execute(
                "UPDATE workstreams SET state=?, prev_state=NULL, updated_at=? WHERE ticket=? AND id=?",
                (target, now, ws["ticket"], ws["id"]),
            )
            report["states_reset"] += 1
            rt.db.timeline(
                ws["ticket"], "state_recovered", "runtime",
                f"{ws['id']} reset {state} -> {target}",
                {"workstream": ws["id"], "state": target}, at=now, conn=conn,
            )

    # 5. Remove orphaned detached gate worktrees, prune missing, keep persistent.
    try:
        worktrees = rt.git.list_worktrees()
        gates_root = (rt.repo / ".factory" / "gates").resolve()
        for wt in worktrees:
            p = wt.get("path")
            if not p:
                continue
            try:
                rp = Path(p).resolve()
            except OSError:
                continue
            in_gates = False
            try:
                rp.relative_to(gates_root)
                in_gates = True
            except ValueError:
                in_gates = False
            if in_gates:
                if rp.exists():
                    if rt.git.worktree_remove(rp, force=True):
                        report["gate_worktrees_removed"] += 1
                    elif not wt.get("prunable"):
                        shutil.rmtree(rp, ignore_errors=True)
                    else:
                        rt.git.worktree_prune()
                        report["gate_worktrees_removed"] += 1
                else:
                    rt.git.worktree_prune()
                    report["gate_worktrees_removed"] += 1
        # Also clean any gate directories left on disk but not registered.
        if (rt.repo / ".factory" / "gates").exists():
            registered = {str(Path(w.get("path", "")).resolve()) for w in rt.git.list_worktrees() if w.get("path")}
            for dirpath, dirnames, filenames in list(
                __import__("os").walk(rt.repo / ".factory" / "gates")
            ):
                p = Path(dirpath)
                if p.is_dir() and str(p.resolve()) not in registered:
                    # only remove leaf dirs whose parent chain leads to gates path
                    if not any(Path(x).is_dir() for x in p.iterdir()) if p.exists() else False:
                        p.rmdir()
            rt.git.worktree_prune()
    except Exception as exc:
        rt.log(None, "recovery_git_warning", f"gate worktree cleanup warning: {exc}", None)

    # 6. Reconcile pending outbound deliveries by marker.
    with rt.db.read() as conn:
        pending = list(conn.execute("SELECT * FROM deliveries WHERE state IN ('pending','failed') ORDER BY idempotency_key").fetchall())
    runtime_review_ids: set[str] = set()
    for d in pending:
        key = d["idempotency_key"]
        kind = d["kind"]
        mk = _marker_for_delivery(key, kind)
        if mk is None:
            continue
        marker_kind, marker_key = mk
        marker = f"<!-- switchyard:{marker_kind}:{marker_key} -->"
        if kind in ("breakdown-comment", "human-question", "status-comment") and d["ticket"] is not None:
            try:
                comments = rt.gh.issue_comments(int(d["ticket"]))
            except Exception:
                continue
            for c in comments:
                cbody = c.get("body") if isinstance(c, dict) else None
                if isinstance(cbody, str) and marker in cbody:
                    cid = str(c.get("id")) if c.get("id") is not None else None
                    if sha256_hex(cbody) == d["body_sha"]:
                        with rt.db.tx() as conn:
                            conn.execute(
                                "UPDATE deliveries SET state='posted', remote_id=?, last_error=NULL, updated_at=? WHERE idempotency_key=?",
                                (cid, now, key),
                            )
                    else:
                        with rt.db.tx() as conn:
                            conn.execute(
                                "UPDATE deliveries SET state='conflict', remote_id=?, last_error='marker hit with different content', updated_at=? WHERE idempotency_key=?",
                                (cid, now, key),
                            )
                    report["deliveries_reconciled"] += 1
                    break
        elif kind == "pr":
            parts = key[len("pr:") :].split(":")
            if len(parts) != 2:
                continue
            ticket = int(parts[0])
            wsid = parts[1]
            try:
                ws = rt.db.get_workstream(ticket, wsid)
                if ws is None:
                    continue
                pr = rt.gh.find_pr_by_head(ws["branch"])
            except Exception:
                continue
            if pr is not None:
                num = int(pr["number"])
                with rt.db.tx() as conn:
                    conn.execute(
                        "UPDATE deliveries SET state='posted', remote_id=?, last_error=NULL, updated_at=? WHERE idempotency_key=?",
                        (str(num), now, key),
                    )
                    conn.execute("UPDATE workstreams SET pr_number=?, updated_at=? WHERE ticket=? AND id=?", (num, now, ticket, wsid))
                if rt.meta_get(f"pr_seen_state:{ticket}:{num}") is None:
                    from .sync import pr_state_key_from_view

                    rt.meta_set(f"pr_seen_state:{ticket}:{num}", pr_state_key_from_view(pr))
                report["deliveries_reconciled"] += 1
        elif kind == "review":
            parts = key[len("review:") :].split(":")
            if len(parts) != 3:
                continue
            ticket = int(parts[0])
            wsid, sha = parts[1], parts[2]
            ws = rt.db.get_workstream(ticket, wsid)
            if ws is None or ws["pr_number"] is None:
                continue
            try:
                reviews = rt.gh.list_reviews(int(ws["pr_number"]))
            except Exception:
                continue
            for rev in reviews:
                rbody = rev.get("body") if isinstance(rev, dict) else None
                if isinstance(rbody, str) and marker in rbody:
                    rid = str(rev.get("id")) if rev.get("id") is not None else None
                    if sha256_hex(rbody) == d["body_sha"]:
                        state_new = "posted"
                        err = None
                    else:
                        state_new = "conflict"
                        err = "marker hit with different content"
                    with rt.db.tx() as conn:
                        conn.execute(
                            "UPDATE deliveries SET state=?, remote_id=?, last_error=?, updated_at=? WHERE idempotency_key=?",
                            (state_new, rid, err, now, key),
                        )
                    report["deliveries_reconciled"] += 1
                    break

    # 7. Re-synthesise missing internal result events once.
    with rt.db.read() as conn:
        terminal_runs = list(
            conn.execute(
                "SELECT * FROM runs WHERE state IN ('accepted','rejected','failed','cancelled','abandoned') ORDER BY id"
            ).fetchall()
        )
    for run in terminal_runs:
        dedupe = f"worker:{run['id']}"
        with rt.db.read() as conn:
            exists = conn.execute("SELECT 1 FROM events WHERE dedupe_key=?", (dedupe,)).fetchone()
        if exists is not None:
            continue
        outcome = "accepted" if run["state"] == "accepted" else "rejected"
        reason = run["error"] or run["state"]
        add_worker_event(
            rt,
            run["id"],
            run["ticket"],
            run["role"],
            run["workstream_id"],
            outcome,
            None if outcome == "accepted" else reason,
            {"recovered": True, "run_state": run["state"]},
        )
        report["events_resynthesised"] += 1

    if any(v for k, v in report.items() if k not in ("deliveries_reconciled",)):
        rt.log(None, "recovery", f"recovery: {report}", report)
    return report
