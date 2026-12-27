"""Gated merge requests, merge command execution and finish-state checks."""
from __future__ import annotations

import fnmatch
import json
from typing import Any

from .context import Runtime
from .worktrees import protected_match


def _record_decision(
    rt: Runtime,
    ticket: int,
    summary: str,
    data: dict[str, Any],
    *,
    dedupe_key: str | None = None,
) -> None:
    rt.log(ticket, "decision", summary, data, dedupe_key=dedupe_key)


def _review_gate_clean_at(rt: Runtime, ticket: int, wsid: str, sha: str) -> bool:
    gates = [
        g for g in rt.db.list_gates(ticket, wsid)
        if g["kind"] == "review" and g["commit_sha"] == sha and g["passed"] == 1 and g["verdict"] == "clean"
    ]
    if not gates:
        return False
    g = gates[-1]
    try:
        out = json.loads(g["output_json"] or "{}")
    except ValueError:
        out = {}
    blocking = out.get("blocking_findings", [])
    return isinstance(blocking, list) and len(blocking) == 0


def _validation_gate_passed_at(rt: Runtime, ticket: int, wsid: str, sha: str) -> bool:
    gates = [
        g for g in rt.db.list_gates(ticket, wsid)
        if g["kind"] == "validation" and g["commit_sha"] == sha and g["passed"] == 1 and g["verdict"] == "pass"
    ]
    if not gates:
        return False
    g = gates[-1]
    try:
        cmds = json.loads(g["commands_json"] or "[]")
    except ValueError:
        cmds = []
    return bool(cmds) and all(c.get("exit_code") == 0 and not c.get("timed_out") for c in cmds)


def handle_request_merge(
    rt: Runtime,
    ticket: int,
    action: dict[str, Any],
    plan_id: str,
    action_index: int = 0,
) -> dict[str, Any]:
    wsid = action["workstream_id"]
    ws_row = rt.db.get_workstream(ticket, wsid)
    ws = dict(ws_row) if ws_row is not None else None
    sha = ws["candidate_sha"] if ws else None
    expected = action.get("expected_commit")
    dedupe = f"decision:request_merge:{plan_id}:{action_index}:{wsid}"

    def finish(result: str, reason: str | None, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        data = {
            "decision": "request_merge",
            "plan_id": plan_id,
            "workstream": wsid,
            "sha": sha,
            "expected_commit": expected,
            "result": result,
            "reason": reason,
        }
        if extra:
            data.update(extra)
        label = "merged" if result == "merged" else (reason or result)
        _record_decision(
            rt,
            ticket,
            f"request_merge {wsid}: {result}" + (f" ({label})" if label else ""),
            data,
            dedupe_key=dedupe,
        )
        return data

    if rt.cfg.get("autonomy_policy") == "human-only":
        return finish("refused", "policy_human_only")
    if ws is None:
        return finish("refused", "unknown_workstream")
    if expected is not None and expected != sha:
        return finish("refused", "stale_commit")
    with rt.db.read() as conn:
        trow = conn.execute("SELECT * FROM tickets WHERE number=?", (ticket,)).fetchone()
        open_q = conn.execute("SELECT 1 FROM questions WHERE ticket=? AND state='open' LIMIT 1", (ticket,)).fetchone()
    if (
        rt.is_paused()
        or trow is None
        or trow["cancel_requested"]
        or trow["state"] in ("needs_human", "blocked", "parked", "stopped", "cancelled", "done")
        or open_q is not None
    ):
        return finish("refused", "ticket_blocked")
    if not sha:
        return finish("refused", "gates_not_satisfied")
    if not _validation_gate_passed_at(rt, ticket, wsid, sha):
        return finish("refused", "gates_not_satisfied")
    if not _review_gate_clean_at(rt, ticket, wsid, sha):
        return finish("refused", "gates_not_satisfied")
    if ws.get("validation_sha") != sha or ws.get("validation_passed") != 1:
        return finish("refused", "gates_not_satisfied")
    if ws.get("review_sha") != sha or ws.get("review_verdict") != "clean":
        return finish("refused", "gates_not_satisfied")
    try:
        files = rt.git.diff_name_only(ws["base_sha"], sha, rt.repo)
    except Exception:
        return finish("refused", "gates_not_satisfied")
    for path in files:
        if protected_match(path, rt.cfg.get("protected_paths", [])):
            return finish("refused", "gates_not_satisfied")
    if not ws.get("pr_number"):
        return finish("refused", "pr_not_ready")
    pr_number = int(ws["pr_number"])
    try:
        view = rt.gh.view_pr(pr_number)
    except Exception as exc:
        return finish("refused", "pr_not_ready", {"detail": str(exc)})
    if (
        view.get("state") not in ("OPEN", "open")
        or view.get("merged") is True
        or view.get("headRefOid") != sha
        or view.get("mergeable") != "MERGEABLE"
    ):
        return finish(
            "refused",
            "pr_not_ready",
            {
                "pr_state": view.get("state"),
                "head": view.get("headRefOid"),
                "mergeable": view.get("mergeable"),
            },
        )
    method = rt.cfg.get("merge_method", "squash")
    res = rt.gh.merge_pr(pr_number, method, sha)
    if not res.ok:
        detail = res.stderr_text.strip() or res.stdout_text.strip()
        return finish("merge_command_failed", "merge_command_failed", {"detail": detail, "pr": pr_number})
    try:
        after = rt.gh.view_pr(pr_number)
    except Exception as exc:
        return finish("merge_command_failed", "merge_command_failed", {"detail": str(exc), "pr": pr_number})
    if not (after.get("merged") is True or after.get("state") == "MERGED"):
        return finish("merge_command_failed", "merge_command_failed", {"detail": "PR not merged after merge command", "pr": pr_number})
    merge_commit = after.get("mergeCommit")
    merge_sha = None
    if isinstance(merge_commit, dict):
        merge_sha = merge_commit.get("oid") or merge_commit.get("sha")
    elif isinstance(merge_commit, str):
        merge_sha = merge_commit
    if not merge_sha:
        merge_sha = after.get("merge_commit") or ""
    with rt.db.tx() as conn:
        conn.execute(
            "UPDATE workstreams SET state='merged', updated_at=? WHERE ticket=? AND id=?",
            (rt.now(), ticket, wsid),
        )
        if merge_sha:
            rt.db.set_meta(f"merge_sha:{ticket}:{wsid}", merge_sha, conn)
        rt.db.set_meta(
            f"pr_seen_state:{ticket}:{pr_number}",
            f"{str(after.get('state') or 'MERGED').upper()}:{merge_sha or ''}",
            conn,
        )
    return finish("merged", None, {"pr": pr_number, "merge_commit": merge_sha, "method": method})


def check_finish_state(rt: Runtime, ticket: int, outcome: str) -> tuple[bool, str | None]:
    with rt.db.read() as conn:
        trow = conn.execute("SELECT * FROM tickets WHERE number=?", (ticket,)).fetchone()
        open_q = conn.execute("SELECT 1 FROM questions WHERE ticket=? AND state='open' LIMIT 1", (ticket,)).fetchone()
    ws_rows = [dict(r) for r in rt.db.list_workstreams(ticket)]
    if outcome == "pr_ready":
        if open_q is not None:
            return False, "open question present"
        has_open_pr = any(
            w.get("pr_number") is not None and w["state"] not in ("merged", "closed") for w in ws_rows
        )
        runnable_states = {
            "planned",
            "implementing",
            "commit_ready",
            "validating",
            "validated",
            "reviewing",
            "rework_needed",
            "validation_failed",
            "changes_requested",
        }
        if any(w["state"] in runnable_states for w in ws_rows):
            return False, "a runnable gate or workstream remains"
        if not has_open_pr:
            return False, "no open PR"
        return True, None
    if outcome == "blocked":
        if open_q is not None:
            return True, None
        if trow is not None and trow["state"] in ("needs_human", "blocked", "parked", "stopped"):
            return True, None
        return False, "no open question or blocked ticket"
    if outcome == "complete":
        if open_q is not None:
            return False, "open question present"
        if not ws_rows:
            return False, "no workstreams"
        if any(w["state"] not in ("merged", "closed") for w in ws_rows):
            return False, "workstreams remain unmerged"
        return True, None
    return False, "unknown finish outcome"
