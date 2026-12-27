"""Tick orchestration: digest, orchestrator planning, plan execution and effects."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from .. import VERSION
from ..acp import PermissionPolicy
from ..adapters.acp_client import AcpOutcome, run_acp_session
from ..clock import Clock
from ..config import verify_install
from ..ids import plan_id as make_plan_id, run_id as make_run_id, sha256_hex
from ..locks import LockBusy, acquire_lease, execution_lock, release_lease
from .context import InstallError, Runtime, make_runtime
from .events import (
    add_event,
    add_plan_interrupted,
    add_plan_rejected,
    consume_events,
    fire_due_wakeups,
    pending_events,
)
from .human import (
    apply_escalation,
    apply_symbolic_labels,
    ask_question,
)
from .merge import check_finish_state, handle_request_merge
from .plans import PlanFormatError, extract_plan_block, latest_breakdown, static_validate_plan
from .recover import recover
from .sync import sync_github
from .templates import (
    TemplateError,
    post_issue_comment,
    record_comm_failure,
    render_status_comment,
    strip_untrusted,
)
from .workers import execute_dispatch_batch

ALLOWED_ACTIONS = ["dispatch", "wait", "ask_human", "label", "comment", "request_merge", "finish", "noop"]
BLOCKED_STATES = {"needs_human", "blocked", "parked", "stopped", "cancelled", "done"}


def _quote_text(value: Any, limit: int = 4000) -> tuple[str, bool]:
    text = strip_untrusted(value) if isinstance(value, str) else str(value)
    if len(text) > limit:
        return text[:limit], True
    return text, False


def _truncate_obj(obj: Any, limit: int = 4000) -> tuple[Any, bool]:
    if isinstance(obj, str):
        text, cut = _quote_text(obj, limit)
        return text, cut
    if isinstance(obj, list):
        out = []
        any_cut = False
        for x in obj:
            y, c = _truncate_obj(x, limit)
            out.append(y)
            any_cut = any_cut or c
        return out, any_cut
    if isinstance(obj, dict):
        out = {}
        any_cut = False
        for k, v in obj.items():
            y, c = _truncate_obj(v, limit)
            out[str(k)] = y
            any_cut = any_cut or c
        return out, any_cut
    return obj, False


def build_digest(rt: Runtime, ticket: int, events: list[dict[str, Any]]) -> dict[str, Any]:
    issue = rt.current_issue(ticket)
    with rt.db.read() as conn:
        trow = conn.execute("SELECT * FROM tickets WHERE number=?", (ticket,)).fetchone()
        run_count = conn.execute("SELECT COUNT(*) AS c FROM runs WHERE ticket=?", (ticket,)).fetchone()["c"]
        running = conn.execute("SELECT COUNT(*) AS c FROM runs WHERE state IN ('running','cancel_requested')").fetchone()["c"]
        ws_rows = list(conn.execute("SELECT * FROM workstreams WHERE ticket=? ORDER BY id", (ticket,)).fetchall())
        q = conn.execute("SELECT * FROM questions WHERE ticket=? AND state='open' LIMIT 1", (ticket,)).fetchone()
        decisions = list(
            conn.execute(
                "SELECT * FROM timeline WHERE (ticket=? OR ticket IS NULL) ORDER BY id DESC LIMIT 12",
                (ticket,),
            ).fetchall()
        )
    state = trow["state"] if trow else "active"
    issue_rev = trow["issue_rev"] if trow else None
    title, tcut = _quote_text(issue.get("title", ""))
    body, bcut = _quote_text(issue.get("body", ""))
    ticket_digest = {
        "number": ticket,
        "title": title,
        "title_truncated": tcut,
        "body_excerpt": body,
        "body_truncated": bcut,
        "truncated": bool(tcut or bcut),
        "labels": issue.get("labels", []),
        "state": state,
        "issue_state": issue.get("state", "OPEN"),
        "issue_rev": issue_rev,
    }
    events_digest = []
    for ev in events:
        payload, pcut = _truncate_obj(ev.get("payload") or {})
        kind = ev["kind"]
        if kind == "worker_result_rejected":
            kind = "worker_result"
        item = {
            "id": ev["id"],
            "kind": kind,
            "source": ev["source"],
            "dedupe_key": ev["dedupe_key"],
            "payload": payload,
            "truncated": pcut,
        }
        events_digest.append(item)
    b = latest_breakdown(rt, ticket, issue_rev)
    breakdown_digest = None
    if b is not None:
        res, cut = _truncate_obj(b["result"])
        breakdown_digest = {
            "version": b["version"],
            "issue_rev": b["issue_rev"],
            "result": res,
            "truncated": cut,
            "created_at": b["created_at"],
        }
    ws_digest = []
    for w in ws_rows:
        deps = json.loads(w["depends_on_json"] or "[]")
        gates = [dict(g) for g in rt.db.list_gates(ticket, w["id"])]
        val_gates = [g for g in gates if g["kind"] == "validation"]
        rev_gates = [g for g in gates if g["kind"] == "review"]
        val_latest = None
        if val_gates:
            g = val_gates[-1]
            val_latest = {"sha": g["commit_sha"], "passed": bool(g["passed"]), "verdict": g["verdict"], "reason": g["reason"]}
        rev_latest = None
        if rev_gates:
            g = rev_gates[-1]
            rev_latest = {"sha": g["commit_sha"], "passed": bool(g["passed"]), "verdict": g["verdict"], "reason": g["reason"]}
        ws_digest.append(
            {
                "id": w["id"],
                "state": w["state"],
                "title": _quote_text(w["title"])[0],
                "summary": _quote_text(w["summary"])[0],
                "depends_on": deps,
                "base_sha": w["base_sha"],
                "attempts": {"implementation": w["impl_attempts"]},
                "candidate_sha": w["candidate_sha"],
                "pr": {"number": w["pr_number"], "head": w["candidate_sha"]} if w["pr_number"] is not None else None,
                "validation": val_latest or {"sha": w["validation_sha"], "passed": bool(w["validation_passed"]) if w["validation_passed"] is not None else None},
                "review": rev_latest or ({"sha": w["review_sha"], "verdict": w["review_verdict"]} if w["review_sha"] else None),
                "gate_shas": {"validation": [g["commit_sha"] for g in val_gates], "review": [g["commit_sha"] for g in rev_gates]},
            }
        )
    open_question = None
    if q is not None:
        qbody, qcut = _quote_text(q["body"])
        open_question = {
            "id": q["id"],
            "body": qbody,
            "truncated": qcut,
            "asked_at": q["asked_at"],
        }
    recent_decisions = []
    for d in decisions:
        try:
            data = json.loads(d["data_json"]) if d["data_json"] else None
        except ValueError:
            data = None
        data_t, dcut = _truncate_obj(data)
        recent_decisions.append(
            {
                "at": d["at"],
                "kind": d["kind"],
                "actor": d["actor"],
                "summary": _quote_text(d["summary"])[0],
                "truncated": dcut,
                "data": data_t,
            }
        )
    cfg = rt.cfg
    digest = {
        "ticket": ticket_digest,
        "events": events_digest,
        "breakdown": breakdown_digest,
        "workstreams": ws_digest,
        "open_question": open_question,
        "budgets": {
            "used": int(run_count),
            "limits": {
                "max_attempts_per_ticket": cfg["budgets"]["max_attempts_per_ticket"],
                "max_attempts_per_workstream": cfg["budgets"]["max_attempts_per_workstream"],
                "max_concurrent_workstreams": cfg["budgets"]["max_concurrent_workstreams"],
            },
        },
        "capacity": {"limit": cfg["budgets"]["max_concurrent_workstreams"], "running": int(running)},
        "policy": {
            "autonomy": cfg["autonomy_policy"],
            "escalation": cfg["escalation_preference"],
            "merge_method": cfg.get("merge_method", "squash"),
            "protected_paths": cfg.get("protected_paths", []),
        },
        "managed_labels": ["trigger", "working", "needs_human", "blocked", "pr_ready", "done"],
        "label_names": cfg["labels"],
        "allowed_actions": ALLOWED_ACTIONS,
        "recent_decisions": recent_decisions,
    }
    return digest


def _digest_json(digest: dict[str, Any]) -> tuple[str, str]:
    canonical = json.dumps(digest, sort_keys=True, separators=(",", ":"))
    digest_hash = sha256_hex(canonical)
    stored = dict(digest)
    stored["_digest_hash"] = digest_hash
    return json.dumps(stored, sort_keys=True), digest_hash


def _record_plan(
    rt: Runtime,
    plan_id: str,
    ticket: int,
    event_ids: list[int],
    digest_json: str,
    raw_output: str,
    plan_json: str | None,
    status: str,
    reason: str | None = None,
) -> None:
    now = rt.now()
    with rt.db.tx() as conn:
        conn.execute(
            "INSERT INTO plans(id, ticket, event_ids_json, digest_json, raw_output, plan_json, status, reason, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                plan_id,
                ticket,
                json.dumps(event_ids),
                digest_json,
                raw_output,
                plan_json,
                status,
                reason,
                now,
                now,
            ),
        )
    consume_events(rt, event_ids)


def _consecutive_rejections(rt: Runtime, ticket: int) -> int:
    with rt.db.read() as conn:
        rows = list(conn.execute("SELECT status FROM plans WHERE ticket=? ORDER BY rowid DESC", (ticket,)).fetchall())
    count = 0
    for r in rows:
        if r["status"] == "rejected":
            count += 1
        else:
            break
    return count


def _accepted_plan_count(rt: Runtime, ticket: int) -> int:
    with rt.db.read() as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM plans WHERE ticket=? AND status!='rejected'", (ticket,)).fetchone()
    return int(row["c"])


def _reject_plan(
    rt: Runtime,
    ticket: int,
    pending: list[dict[str, Any]],
    digest_json: str,
    raw_output: str,
    plan_json: str | None,
    reason: str,
    detail: str | None = None,
) -> None:
    plan_id = make_plan_id()
    event_ids = [e["id"] for e in pending]
    _record_plan(rt, plan_id, ticket, event_ids, digest_json, raw_output[:20000], plan_json, "rejected", reason)
    add_plan_rejected(rt, plan_id, ticket, reason)
    rt.log(
        ticket,
        "plan_rejected",
        f"plan {plan_id} rejected: {reason}",
        {"plan": plan_id, "reason": reason, "detail": detail},
        actor="runtime",
    )
    if reason == "budget_exhausted":
        apply_escalation(rt, ticket, "budget_exhausted", f"attempt budget exhausted ({detail or reason})")
    else:
        streak = _consecutive_rejections(rt, ticket)
        limit = int(rt.limits.get("max_rejected_plans", 3))
        if streak >= limit:
            incident = f"rejected_streak:{ticket}:{_accepted_plan_count(rt, ticket)}"
            apply_escalation(
                rt,
                ticket,
                incident,
                f"{streak} consecutive orchestrator plans rejected (last: {reason})",
            )


def _invoke_orchestrator(rt: Runtime, ticket: int, pending: list[dict[str, Any]]) -> AcpOutcome:
    digest = build_digest(rt, ticket, pending)
    digest_stored, digest_hash = _digest_json(digest)
    role_prompt = rt.read_agent_prompt("orchestrator")
    orch_id = make_run_id()
    header = f"SWITCHYARD_ROLE=orchestrator\nSWITCHYARD_TICKET={ticket}\nSWITCHYARD_RUN={orch_id}\n\n"
    prompt_text = (
        header
        + role_prompt
        + "\n\n<<<SWITCHYARD_CONTEXT\n"
        + json.dumps(digest, sort_keys=True)
        + "\nSWITCHYARD_CONTEXT>>>\n"
    )
    policy = PermissionPolicy("orchestrator", rt.repo)

    def control_poll() -> str | None:
        return rt.cancel_flag(ticket=ticket)

    outcome = run_acp_session(
        repo=rt.repo,
        factory_dir=rt.factory_dir,
        db=rt.db,
        cfg=rt.cfg,
        acp_argv=rt.acp_argv,
        clock=rt.clock,
        role="orchestrator",
        ticket=ticket,
        workstream_id=None,
        cwd=rt.repo,
        run_id=orch_id,
        prompt_text=prompt_text,
        policy=policy,
        control_poll=control_poll,
        allow_resume=True,
        env_extra=rt.env,
    )
    for i, dec in enumerate(outcome.decisions):
        rt.log(
            None,
            "permission",
            f"orchestrator {dec.get('kind')} {'allowed' if dec.get('allowed') else 'denied'}: {dec.get('reason')}",
            dec,
            dedupe_key=f"permission:{orch_id}:{i}",
        )
    outcome.__dict__["_digest_stored"] = digest_stored
    outcome.__dict__["_digest_hash"] = digest_hash
    outcome.__dict__["_orch_id"] = orch_id
    return outcome


def _interrupt_plan(rt: Runtime, plan_id: str, ticket: int, reason: str) -> None:
    with rt.db.tx() as conn:
        conn.execute(
            "UPDATE plans SET status='interrupted', reason=?, updated_at=? WHERE id=?",
            (reason, rt.now(), plan_id),
        )
    add_plan_interrupted(rt, plan_id, ticket, reason)
    rt.log(ticket, "plan_interrupted", f"plan {plan_id} interrupted: {reason}", {"plan": plan_id, "reason": reason})


def _execute_effects(rt: Runtime, plan_id: str, ticket: int, plan: dict[str, Any]) -> str:
    """Run effect-only actions sequentially; returns completed|interrupted."""
    actions = plan["actions"]
    for idx, action in enumerate(actions):
        if rt.is_paused():
            _interrupt_plan(rt, plan_id, ticket, "paused")
            return "interrupted"
        cf = rt.cancel_flag(ticket=ticket)
        if cf == "pause":
            _interrupt_plan(rt, plan_id, ticket, "paused")
            return "interrupted"
        if cf == "cancel" or rt.ticket_blocked(ticket):
            _interrupt_plan(rt, plan_id, ticket, "ticket_blocked")
            return "interrupted"
        typ = action["action"]
        if typ == "label":
            add = action.get("add") or []
            remove = action.get("remove") or []
            apply_symbolic_labels(rt, ticket, add=add, remove=remove, reason=action.get("reason", ""))
            rt.log(ticket, "decision", f"label action: +{add} -{remove}", {
                "decision": "label", "plan_id": plan_id, "add": add, "remove": remove, "reason": action.get("reason")
            })
        elif typ == "comment":
            key = f"ticket-{ticket}:{plan_id}:{idx}"
            try:
                body = render_status_comment(rt, action["summary"], key)
            except TemplateError as exc:
                record_comm_failure(rt, ticket, "status-comment", key, str(exc))
                rt.log(ticket, "decision", f"comment action failed: {exc}", {
                    "decision": "comment", "plan_id": plan_id, "result": "communication_failed", "reason": str(exc)
                })
                continue
            post_issue_comment(
                rt,
                ticket=ticket,
                template_name="status-comment",
                marker_kind="status",
                marker_key=key,
                body=body,
                delivery_key=f"status:{key}",
            )
            rt.log(ticket, "decision", "comment action posted", {
                "decision": "comment", "plan_id": plan_id, "summary": action["summary"], "reason": action.get("reason")
            })
        elif typ == "ask_human":
            qrow, status = ask_question(rt, ticket, action["question"], reason=action.get("reason", ""))
            rt.log(ticket, "decision", f"ask_human action: {status}", {
                "decision": "ask_human", "plan_id": plan_id, "result": status,
                "question": action["question"], "reason": action.get("reason"),
            })
        elif typ == "request_merge":
            handle_request_merge(rt, ticket, action, plan_id, idx)
        elif typ == "noop":
            rt.log(ticket, "decision", "noop", {
                "decision": "noop", "plan_id": plan_id, "reason": action.get("reason")
            })
        elif typ == "finish":
            ok, why = check_finish_state(rt, ticket, action["outcome"])
            if ok:
                if action["outcome"] == "complete":
                    with rt.db.tx() as conn:
                        conn.execute("UPDATE tickets SET state='done', updated_at=? WHERE number=?", (rt.now(), ticket))
                rt.log(ticket, "decision", f"finish {action['outcome']} accepted", {
                    "decision": "finish", "plan_id": plan_id, "outcome": action["outcome"], "result": "accepted",
                    "reason": action.get("reason"),
                })
            else:
                rt.log(ticket, "decision", f"finish {action['outcome']} contradiction: {why}", {
                    "decision": "finish", "plan_id": plan_id, "outcome": action["outcome"], "result": "contradiction",
                    "detail": why, "reason": action.get("reason"),
                })
        elif typ == "wait":
            until = action["until"]
            if until["kind"] == "timer":
                due = rt.after(until["after_seconds"])
                with rt.db.tx() as conn:
                    conn.execute(
                        "INSERT OR IGNORE INTO wakeups(ticket, due_at, reason, plan_id, action_index, state) VALUES (?,?,?,?,?,'pending')",
                        (ticket, due, action.get("reason", ""), plan_id, idx),
                    )
                rt.log(ticket, "decision", f"wait timer until {due}", {
                    "decision": "wait", "plan_id": plan_id, "until": until, "due_at": due, "reason": action.get("reason")
                })
            else:
                rt.log(ticket, "decision", "wait for human", {
                    "decision": "wait", "plan_id": plan_id, "until": until, "reason": action.get("reason")
                })
    return "completed"


def process_ticket_plan(rt: Runtime, ticket: int, pending: list[dict[str, Any]]) -> str:
    outcome = _invoke_orchestrator(rt, ticket, pending)
    digest_stored = outcome.__dict__.get("_digest_stored", "{}")
    digest_hash = outcome.__dict__.get("_digest_hash", "")
    if outcome.cancelled:
        reason = outcome.error or "cancelled"
        rt.log(ticket, "decision", f"orchestrator cancelled: {reason}", {
            "decision": "orchestrator_cancelled", "reason": reason, "ticket": ticket
        })
        return "cancelled"
    if outcome.timed_out or outcome.protocol_error or outcome.error or outcome.stop_reason != "end_turn":
        reason = "orchestrator_timeout" if outcome.timed_out else ("orchestrator_protocol_error" if outcome.protocol_error else f"orchestrator_failed:{outcome.stop_reason or outcome.error}")
        _reject_plan(rt, ticket, pending, digest_stored, outcome.text or (outcome.error or ""), None, reason)
        return "rejected"
    text = outcome.text
    try:
        plan_obj, raw_plan = extract_plan_block(text)
    except PlanFormatError as exc:
        _reject_plan(rt, ticket, pending, digest_stored, text, None, exc.reason, str(exc))
        return "rejected"
    ok, reason, detail = static_validate_plan(rt, ticket, plan_obj, running_runs=None)
    if not ok:
        _reject_plan(rt, ticket, pending, digest_stored, text, json.dumps(plan_obj, sort_keys=True), reason or "invalid_plan", detail)
        return "rejected"
    # Accepted plan: record executing, consume events, then execute.
    plan_id = make_plan_id()
    event_ids = [e["id"] for e in pending]
    _record_plan(rt, plan_id, ticket, event_ids, digest_stored, text, json.dumps(plan_obj, sort_keys=True), "executing", None)
    rt.log(ticket, "plan_accepted", f"plan {plan_id}: {plan_obj['summary']}", {
        "plan": plan_id, "summary": plan_obj["summary"], "actions": plan_obj["actions"], "digest_hash": digest_hash
    })
    actions = plan_obj["actions"]
    if actions and actions[0]["action"] == "dispatch":
        if rt.is_paused() or rt.cancel_flag(ticket=ticket) or rt.ticket_blocked(ticket):
            _interrupt_plan(rt, plan_id, ticket, "paused" if rt.is_paused() else "ticket_blocked")
            return "interrupted"
        execute_dispatch_batch(rt, plan_id, ticket, actions)
        with rt.db.tx() as conn:
            status_row = conn.execute("SELECT status FROM plans WHERE id=?", (plan_id,)).fetchone()
            if status_row and status_row["status"] == "executing":
                conn.execute("UPDATE plans SET status='completed', updated_at=? WHERE id=?", (rt.now(), plan_id))
        rt.log(ticket, "plan_completed", f"plan {plan_id} completed", {"plan": plan_id})
        return "completed"
    status = _execute_effects(rt, plan_id, ticket, plan_obj)
    if status == "completed":
        with rt.db.tx() as conn:
            conn.execute("UPDATE plans SET status='completed', updated_at=? WHERE id=?", (rt.now(), plan_id))
        rt.log(ticket, "plan_completed", f"plan {plan_id} completed", {"plan": plan_id})
    return status


def tick(
    repo: Path,
    *,
    env: dict[str, str] | None = None,
    manual_ticket: int | None = None,
    manual_request_id: str | None = None,
    out=None,
    err=None,
) -> int:
    repo = Path(repo).resolve()
    out = out or sys.stdout
    err = err or sys.stderr
    env = dict(os.environ if env is None else env)
    status = verify_install(repo)
    if not status.valid:
        print(f"switchyard: no valid install ({status.reason}); run switchyard kickoff", file=err)
        return 3
    try:
        with execution_lock(repo):
            return _tick_locked(repo, env=env, manual_ticket=manual_ticket, manual_request_id=manual_request_id, out=out, err=err)
    except LockBusy as exc:
        print(f"switchyard: {exc}", file=err)
        return 1


def _tick_locked(
    repo: Path,
    *,
    env: dict[str, str],
    manual_ticket: int | None,
    manual_request_id: str | None,
    out,
    err,
) -> int:
    try:
        rt = make_runtime(repo, env)
    except InstallError as exc:
        print(f"switchyard: no valid install ({exc}); run switchyard kickoff", file=err)
        return 3
    if rt.is_paused():
        print("switchyard: paused; no sync, dispatch or effects", file=out)
        return 0
    recover(rt)
    tick_owner = None
    with rt.db.tx() as conn:
        tick_owner = acquire_lease(conn, "tick", rt.clock, ttl_seconds=300)
    try:
        try:
            sync_github(rt)
        except Exception as exc:
            rt.log(None, "sync_failed", f"sync failed: {exc}", None)
            print(f"switchyard: sync failed: {exc}", file=err)
            return 1
        fire_due_wakeups(rt)
        if manual_ticket is not None and manual_request_id is not None:
            add_event(
                rt,
                f"manual:{manual_ticket}:{manual_request_id}",
                manual_ticket,
                "manual",
                "manual",
                {"request_id": manual_request_id, "ticket": manual_ticket},
            )
            rt.log(manual_ticket, "manual_trigger", f"manual trigger {manual_request_id}", {"request_id": manual_request_id})
        with rt.db.read() as conn:
            tickets = list(conn.execute("SELECT * FROM tickets ORDER BY number ASC").fetchall())
        exit_code = 0
        for trow in tickets:
            if rt.is_paused():
                break
            number = int(trow["number"])
            with rt.db.read() as conn:
                fresh = conn.execute("SELECT state FROM tickets WHERE number=?", (number,)).fetchone()
            if fresh is None or fresh["state"] in BLOCKED_STATES:
                continue
            pending = pending_events(rt, number)
            if not pending:
                continue
            try:
                process_ticket_plan(rt, number, pending)
            except Exception as exc:
                rt.log(number, "tick_error", f"ticket processing failed: {exc}", {"error": str(exc)})
                print(f"switchyard: ticket #{number} failed: {exc}", file=err)
                exit_code = 1
        return exit_code
    finally:
        if tick_owner is not None:
            with rt.db.tx() as conn:
                release_lease(conn, "tick", tick_owner)


def fire_wakeups_only(rt: Runtime) -> list[int]:
    return fire_due_wakeups(rt)
