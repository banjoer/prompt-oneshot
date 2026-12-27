"""Orchestrator plan block extraction, grammar and static validation."""
from __future__ import annotations

import json
import re
from typing import Any

from ..config import MANAGED_LABELS, WORKSTREAM_ID_RE
from .context import Runtime

WORKER_ROLES = {"ticket-breakdown", "workstream-plan", "implementation", "validation", "code-review"}
SCOPED_ROLES = {"implementation", "validation", "code-review"}
UNSCOPED_ROLES = {"ticket-breakdown", "workstream-plan"}
EFFECT_ACTIONS = {"wait", "ask_human", "label", "comment", "request_merge", "finish", "noop"}
DISPATCH_STATES = {
    "implementation": {"planned", "rework_needed", "validation_failed", "changes_requested"},
    "validation": {"commit_ready", "validation_failed"},
    "code-review": {"validated"},
}
HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
PLAN_FENCE_RE = re.compile(r"```([^\n`]*)\n(.*?)```", re.DOTALL)


class PlanFormatError(ValueError):
    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


def extract_plan_block(text: str) -> tuple[dict[str, Any], str]:
    if not isinstance(text, str):
        raise PlanFormatError("missing_plan_block", "orchestrator output is not text")
    opens = len(re.findall(r"```switchyard-plan(?:\s|\n|$)", text))
    matches = [m for m in PLAN_FENCE_RE.finditer(text) if m.group(1).strip().lower() == "switchyard-plan"]
    if opens != 1 or len(matches) != 1:
        raise PlanFormatError("missing_plan_block" if len(matches) == 0 else "multiple_blocks", "expected exactly one switchyard-plan block")
    raw = matches[0].group(2).strip()
    try:
        obj = json.loads(raw)
    except ValueError as exc:
        raise PlanFormatError("invalid_json", f"plan block is not valid JSON: {exc}") from exc
    if not isinstance(obj, dict):
        raise PlanFormatError("invalid_plan", "plan must be a JSON object")
    return obj, raw


def _reason_ok(val: Any) -> bool:
    return isinstance(val, str) and 0 < len(val) <= 500


def _validate_action_shape(idx: int, action: Any, max_actions: int) -> tuple[str | None, str | None]:
    if not isinstance(action, dict):
        return "invalid_action", f"action {idx} must be an object"
    typ = action.get("action")
    if not isinstance(typ, str):
        return "invalid_action", f"action {idx} missing action name"
    if not _reason_ok(action.get("reason")):
        return "invalid_reason", f"action {idx} needs a non-empty reason (<=500 chars)"
    base = {"action", "reason"}
    if typ == "dispatch":
        allowed = base | {"role", "workstream_id"}
        extra = set(action) - allowed
        if extra:
            return "unknown_field", f"dispatch action has unknown field(s): {sorted(extra)}"
        role = action.get("role")
        if role not in WORKER_ROLES:
            return "bad_role", f"invalid dispatch role {role!r}"
        has_ws = "workstream_id" in action
        if role in UNSCOPED_ROLES:
            if has_ws:
                return "unscoped_workstream", f"role {role} must not carry workstream_id"
        else:
            ws = action.get("workstream_id")
            if not isinstance(ws, str) or not ws:
                return "missing_workstream", f"role {role} requires workstream_id"
        return None, None
    if typ in EFFECT_ACTIONS:
        if typ == "wait":
            allowed = base | {"until"}
            extra = set(action) - allowed
            if extra:
                return "unknown_field", f"wait action has unknown field(s): {sorted(extra)}"
            until = action.get("until")
            if not isinstance(until, dict):
                return "invalid_action", "wait.until must be an object"
            kind = until.get("kind")
            if kind == "timer":
                if set(until) != {"kind", "after_seconds"}:
                    return "unknown_field", "timer wait must have exactly kind and after_seconds"
                secs = until.get("after_seconds")
                if isinstance(secs, bool) or not isinstance(secs, int) or not (1 <= secs <= 86400):
                    return "invalid_action", "wait.after_seconds must be integer 1..86400"
            elif kind == "human":
                if set(until) != {"kind"}:
                    return "unknown_field", "human wait must have exactly kind"
            else:
                return "invalid_action", "wait.until.kind must be timer or human"
            return None, None
        if typ == "ask_human":
            allowed = base | {"question"}
            extra = set(action) - allowed
            if extra:
                return "unknown_field", f"ask_human has unknown field(s): {sorted(extra)}"
            q = action.get("question")
            if not isinstance(q, str) or not (1 <= len(q) <= 2000):
                return "invalid_action", "ask_human.question must be 1..2000 chars"
            return None, None
        if typ == "label":
            allowed = base | {"add", "remove"}
            extra = set(action) - allowed
            if extra:
                return "unknown_field", f"label action has unknown field(s): {sorted(extra)}"
            add = action.get("add", [])
            remove = action.get("remove", [])
            if not isinstance(add, list) or not isinstance(remove, list):
                return "invalid_action", "label add/remove must be lists"
            names = []
            for n in add + remove:
                if not isinstance(n, str) or n not in MANAGED_LABELS:
                    return "unmanaged_label", f"unmanaged label {n!r}"
                names.append(n)
            if not add and not remove:
                return "invalid_action", "label action must add or remove at least one managed label"
            if len(add) != len(set(add)) or len(remove) != len(set(remove)):
                return "invalid_action", "label lists must not contain duplicates"
            if set(add) & set(remove):
                return "invalid_action", "label add/remove must be disjoint"
            return None, None
        if typ == "comment":
            allowed = base | {"summary"}
            extra = set(action) - allowed
            if extra:
                return "unknown_field", f"comment has unknown field(s): {sorted(extra)}"
            s = action.get("summary")
            if not isinstance(s, str) or not (1 <= len(s) <= 2000):
                return "invalid_action", "comment.summary must be 1..2000 chars"
            return None, None
        if typ == "request_merge":
            allowed = base | {"workstream_id", "expected_commit"}
            extra = set(action) - allowed
            if extra:
                return "unknown_field", f"request_merge has unknown/override field(s): {sorted(extra)}"
            ws = action.get("workstream_id")
            if not isinstance(ws, str) or not ws:
                return "missing_workstream", "request_merge requires workstream_id"
            if "expected_commit" in action:
                ec = action["expected_commit"]
                if not isinstance(ec, str) or not HEX40_RE.match(ec):
                    return "invalid_action", "expected_commit must be 40 lowercase hex chars"
            return None, None
        if typ == "finish":
            allowed = base | {"outcome"}
            extra = set(action) - allowed
            if extra:
                return "unknown_field", f"finish has unknown field(s): {sorted(extra)}"
            out = action.get("outcome")
            if out not in ("pr_ready", "blocked", "complete"):
                return "invalid_action", "finish.outcome invalid"
            return None, None
        if typ == "noop":
            if set(action) != base:
                return "unknown_field", "noop only allows action and reason"
            return None, None
    return "invalid_action", f"unknown action type {typ!r}"


def latest_breakdown(rt: Runtime, ticket: int, issue_rev: str | None) -> dict[str, Any] | None:
    if issue_rev is None:
        return None
    with rt.db.read() as conn:
        row = conn.execute(
            "SELECT * FROM breakdowns WHERE ticket=? AND issue_rev=? ORDER BY version DESC LIMIT 1",
            (ticket, issue_rev),
        ).fetchone()
    if row is None:
        return None
    out = dict(row)
    try:
        out["result"] = json.loads(row["result_json"])
    except ValueError:
        out["result"] = {}
    return out


def next_breakdown_version(rt: Runtime, ticket: int) -> int:
    with rt.db.read() as conn:
        row = conn.execute("SELECT COALESCE(MAX(version),0) AS m FROM breakdowns WHERE ticket=?", (ticket,)).fetchone()
    return int(row["m"]) + 1


def _relevant_reply_since(rt: Runtime, ticket: int, since: str) -> bool:
    with rt.db.read() as conn:
        row = conn.execute(
            "SELECT 1 FROM events WHERE ticket=? AND kind='human_reply' AND created_at > ? LIMIT 1",
            (ticket, since),
        ).fetchone()
        if row:
            return True
        row2 = conn.execute(
            "SELECT 1 FROM questions WHERE ticket=? AND answered_at IS NOT NULL AND answered_at > ? LIMIT 1",
            (ticket, since),
        ).fetchone()
        return row2 is not None


def static_validate_plan(
    rt: Runtime,
    ticket: int,
    plan: Any,
    *,
    running_runs: int | None = None,
) -> tuple[bool, str | None, str | None]:
    """Return (ok, reason_code, detail)."""
    if not isinstance(plan, dict):
        return False, "invalid_plan", "plan must be an object"
    if set(plan) != {"summary", "actions"}:
        return False, "unknown_field", f"plan must have exactly summary and actions; got {sorted(plan)}"
    summary = plan.get("summary")
    if not isinstance(summary, str) or not summary.strip() or len(summary) > 500:
        return False, "invalid_summary", "summary must be a non-empty string <=500 chars"
    actions = plan.get("actions")
    limit = int(rt.limits.get("max_plan_actions", 16))
    if not isinstance(actions, list) or not (1 <= len(actions) <= limit):
        return False, "max_plan_actions", f"actions must be 1..{limit}"
    kinds: list[str] = []
    for idx, action in enumerate(actions):
        reason, detail = _validate_action_shape(idx, action, limit)
        if reason:
            return False, reason, detail
        typ = action["action"]
        kinds.append(typ)
        if typ in ("wait", "ask_human", "finish", "noop") and idx != len(actions) - 1:
            return False, "terminal_not_last", f"{typ} must be the last action"
        if typ in ("finish", "noop") and len(actions) != 1:
            return False, "terminal_not_only", f"{typ} must be the only action"
    has_dispatch = "dispatch" in kinds
    other = [k for k in kinds if k != "dispatch"]
    if has_dispatch and other:
        return False, "mixed_plan", "plan must be dispatch-only or effect-only"
    if not has_dispatch and not other:
        return False, "invalid_plan", "empty plan"

    with rt.db.read() as conn:
        ticket_row = conn.execute("SELECT * FROM tickets WHERE number=?", (ticket,)).fetchone()
        issue_rev = ticket_row["issue_rev"] if ticket_row else None
        ws_rows = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM workstreams WHERE ticket=?", (ticket,)).fetchall()}
        all_runs = list(conn.execute("SELECT * FROM runs WHERE ticket=?", (ticket,)).fetchall())
        if running_runs is None:
            active = conn.execute(
                "SELECT COUNT(*) AS c FROM runs WHERE state IN ('running','cancel_requested')"
            ).fetchone()["c"]
            running_runs = int(active)
    if has_dispatch:
        # Dispatch-only plan.
        seen_ws: set[str] = set()
        seen_unscoped: set[str] = set()
        pre_breakdown = latest_breakdown(rt, ticket, issue_rev)
        for act in actions:
            role = act["role"]
            if role in UNSCOPED_ROLES:
                if role in seen_unscoped:
                    return False, "duplicate_workstream", f"duplicate {role} dispatch"
                seen_unscoped.add(role)
                if role == "ticket-breakdown":
                    if pre_breakdown is not None:
                        ready = bool(pre_breakdown["result"].get("ready"))
                        if ready:
                            return False, "breakdown_not_ready", "an accepted ready breakdown already exists for this issue revision"
                        if not _relevant_reply_since(rt, ticket, pre_breakdown["created_at"]):
                            return False, "breakdown_not_ready", "ready:false breakdown needs a relevant human reply before re-breakdown"
                elif role == "workstream-plan":
                    if pre_breakdown is None or not bool(pre_breakdown["result"].get("ready")):
                        return False, "breakdown_not_ready", "workstream-plan requires an accepted ready breakdown"
                    if ws_rows:
                        return False, "workstreams_exist", "workstream-plan cannot run when workstreams already exist"
                continue
            wsid = act["workstream_id"]
            if wsid in seen_ws:
                return False, "duplicate_workstream", f"duplicate dispatch for workstream {wsid}"
            seen_ws.add(wsid)
            ws = ws_rows.get(wsid)
            if ws is None:
                return False, "unknown_workstream", f"workstream {wsid} does not exist"
            state = ws["state"]
            if state in ("implementing", "validating", "reviewing"):
                return False, "wrong_state", f"workstream {wsid} is in transient state {state}"
            active_for_ws = [
                r for r in all_runs
                if r["workstream_id"] == wsid and r["state"] in ("running", "cancel_requested")
            ]
            if active_for_ws:
                return False, "wrong_state", f"workstream {wsid} has an active run"
            if state not in DISPATCH_STATES.get(role, set()):
                return False, "wrong_state", f"role {role} not allowed from state {state}"
            if role == "implementation":
                deps = json.loads(ws["depends_on_json"] or "[]")
                for dep in deps:
                    dep_row = ws_rows.get(dep)
                    if dep_row is None or dep_row["state"] != "merged":
                        return False, "dependency_blocked", f"workstream {wsid} depends on unmet {dep}"
            if role == "validation" and not ws["candidate_sha"]:
                return False, "wrong_state", f"validation requires a candidate commit for {wsid}"
            if role == "code-review":
                if ws["validation_passed"] != 1 or ws["validation_sha"] != ws["candidate_sha"]:
                    return False, "gates_not_satisfied", "review requires a passing validation gate at the candidate commit"
        # Capacity and budgets.
        if len(actions) + int(running_runs) > int(rt.budgets["max_concurrent_workstreams"]):
            return False, "capacity_exceeded", (
                f"{len(actions)} dispatch + {running_runs} running exceeds limit {rt.budgets['max_concurrent_workstreams']}"
            )
        total_used = len(all_runs)
        if total_used + len(actions) > int(rt.budgets["max_attempts_per_ticket"]):
            return False, "budget_exhausted", "ticket attempt budget exceeded"
        for act in actions:
            if act["role"] == "implementation":
                ws = ws_rows.get(act["workstream_id"])
                if ws is not None and int(ws["impl_attempts"]) >= int(rt.budgets["max_attempts_per_workstream"]):
                    return False, "budget_exhausted", f"workstream {act['workstream_id']} attempt budget exceeded"
    else:
        # Effect-only plan.
        for act in actions:
            if act["action"] == "request_merge":
                if act["workstream_id"] not in ws_rows:
                    return False, "unknown_workstream", f"workstream {act['workstream_id']} does not exist"
    return True, None, None
