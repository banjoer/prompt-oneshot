"""Workstream worktree isolation, commit verification, pushes and PR bodies."""
from __future__ import annotations

import fnmatch
import json
import os
from pathlib import Path
import shutil
from typing import Any

from ..config import WORKSTREAM_BRANCH_RE, WORKSTREAM_ID_RE
from ..ids import sha256_hex
from .context import Runtime
from .templates import TemplateError, render_pr, post_pr_body, record_comm_failure, strip_untrusted


class WorkstreamValidationError(ValueError):
    pass


def worktree_rel(ticket: int, wsid: str) -> str:
    return f".factory/worktrees/ticket-{ticket}/{wsid}"


def worktree_path(rt: Runtime, ws_row: dict[str, Any] | Any) -> Path:
    w = ws_row["worktree"] if not isinstance(ws_row, dict) else ws_row["worktree"]
    p = Path(w)
    return p if p.is_absolute() else rt.repo / p


def gate_path(rt: Runtime, ticket: int, wsid: str, sha: str, kind: str) -> Path:
    return rt.repo / ".factory" / "gates" / f"ticket-{ticket}" / wsid / f"{sha[:12]}-{kind}"


def _cleanup_gate_path(rt: Runtime, path: Path) -> None:
    if path.exists():
        rt.git.worktree_remove(path, force=True)
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
    rt.git.worktree_prune()


def create_gate_worktree(rt: Runtime, ticket: int, wsid: str, sha: str, kind: str) -> Path:
    path = gate_path(rt, ticket, wsid, sha, kind)
    _cleanup_gate_path(rt, path)
    rt.git.worktree_add_detached(path, sha)
    return path


def remove_gate_worktree(rt: Runtime, path: Path) -> None:
    try:
        _cleanup_gate_path(rt, path)
    except Exception:
        pass


def cleanup_partial_worktree(rt: Runtime, branch: str, path: Path, delete_branch: bool = True) -> None:
    try:
        if path.exists():
            rt.git.worktree_remove(path, force=True)
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
        rt.git.worktree_prune()
    except Exception:
        pass
    if delete_branch:
        try:
            if rt.git.branch_exists(branch):
                rt.git.delete_branch_force(branch)
        except Exception:
            pass


def ensure_implementation_worktree(rt: Runtime, ticket: int, ws: dict[str, Any]) -> tuple[bool, str | None]:
    """Prepare the persistent worktree for implementation dispatch.

    First dispatch fetches the base branch and creates the branch/worktree from
    the fetched tip. Rework reuses the worktree without fetching a new base and
    resets only unpushed local work to the last accepted candidate (or base).
    """
    branch = ws["branch"]
    if not branch.startswith(f"factory/ticket-{ticket}/"):
        return False, "refusing branch outside factory namespace"
    root = worktree_path(rt, ws)
    base_sha = ws.get("base_sha")
    if base_sha is None:
        try:
            tip = rt.git.fetch(rt.cfg["adapters"]["remote"], rt.base_branch)
        except Exception as exc:
            cleanup_partial_worktree(rt, branch, root, delete_branch=True)
            return False, f"fetch failed: {exc}"
        cleanup_partial_worktree(rt, branch, root, delete_branch=True)
        try:
            rt.git.worktree_add_branch(branch, root, tip)
        except Exception as exc:
            cleanup_partial_worktree(rt, branch, root, delete_branch=True)
            return False, f"worktree creation failed: {exc}"
        with rt.db.tx() as conn:
            conn.execute(
                "UPDATE workstreams SET base_sha=?, updated_at=? WHERE ticket=? AND id=?",
                (tip, rt.now(), ticket, ws["id"]),
            )
        rt.log(ticket, "worktree_created", f"created worktree for {ws['id']} from {tip[:12]}",
               {"workstream": ws["id"], "base_sha": tip, "branch": branch})
        return True, None
    # Reuse existing worktree/branch without fetching.
    if not root.exists():
        try:
            if rt.git.branch_exists(branch):
                rt.git.worktree_add_existing_branch(branch, root)
            else:
                rt.git.worktree_add_branch(branch, root, base_sha)
        except Exception as exc:
            cleanup_partial_worktree(rt, branch, root, delete_branch=False)
            return False, f"worktree reuse failed: {exc}"
    target = ws.get("candidate_sha") or base_sha
    try:
        rt.git.reset_hard(root, target)
        rt.git.clean_untracked(root)
    except Exception as exc:
        return False, f"worktree reset failed: {exc}"
    return True, None


def protected_match(path: str, patterns: list[str]) -> str | None:
    for pat in patterns:
        if fnmatch.fnmatchcase(path, pat):
            return pat
    return None


def verify_implementation_commit(
    rt: Runtime,
    ticket: int,
    ws: dict[str, Any],
    commit: str,
    files_changed: list[str],
) -> tuple[bool, str | None, dict[str, Any]]:
    """Verify a worker-reported commit against git and protected paths."""
    info: dict[str, Any] = {"commit": commit, "files_changed": files_changed}
    root = worktree_path(rt, ws)
    base_sha = ws.get("base_sha")
    if not isinstance(commit, str) or len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit):
        return False, "commit_not_40hex", info
    if not base_sha:
        return False, "missing_base", info
    if not rt.git.commit_exists(commit, root):
        return False, "commit_missing", info
    head = rt.git.rev_parse_head(root)
    if head != commit:
        return False, "commit_not_head", info
    if rt.git.status_porcelain(root).strip():
        return False, "worktree_dirty", info
    if not rt.git.is_ancestor(base_sha, commit, root):
        return False, "not_descended_from_base", info
    prior = ws.get("candidate_sha")
    if prior:
        if commit == prior:
            return False, "no_new_commit", info
        if not rt.git.is_ancestor(prior, commit, root):
            return False, "not_descended_from_prior", info
    if rt.git.commit_count(base_sha, commit, root) < 1:
        return False, "no_new_commit", info
    actual = rt.git.diff_name_only(base_sha, commit, root)
    info["actual_files"] = actual
    if set(actual) != set(files_changed):
        return False, "files_changed_mismatch", info
    for path in actual:
        pat = protected_match(path, rt.cfg.get("protected_paths", []))
        if pat:
            info["protected_pattern"] = pat
            info["protected_path"] = path
            return False, "protected_path_violation", info
    return True, None, info


def reset_worktree_to_accepted(rt: Runtime, ws: dict[str, Any]) -> None:
    root = worktree_path(rt, ws)
    target = ws.get("candidate_sha") or ws.get("base_sha")
    if target and root.exists():
        try:
            rt.git.reset_hard(root, target)
            rt.git.clean_untracked(root)
        except Exception:
            pass


def validate_and_create_workstreams(rt: Runtime, ticket: int, workstreams: Any) -> tuple[bool, str | None, list[dict[str, Any]]]:
    if not isinstance(workstreams, list) or not workstreams:
        return False, "workstreams must be a non-empty list", []
    limit = int(rt.limits.get("max_workstreams_per_ticket", 8))
    if len(workstreams) > limit:
        return False, f"at most {limit} workstreams per ticket", []
    ids: list[str] = []
    cleaned: list[dict[str, Any]] = []
    for w in workstreams:
        if not isinstance(w, dict):
            return False, "workstream must be an object", []
        wsid = w.get("id")
        if not isinstance(wsid, str) or not WORKSTREAM_ID_RE.match(wsid):
            return False, f"invalid workstream id {wsid!r}", []
        if wsid in ids:
            return False, f"duplicate workstream id {wsid}", []
        title = w.get("title")
        summary = w.get("summary")
        if not isinstance(title, str) or not title.strip() or not isinstance(summary, str) or not summary.strip():
            return False, f"workstream {wsid} needs non-empty title and summary", []
        deps = w.get("depends_on", [])
        if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
            return False, f"workstream {wsid} depends_on must be a list of ids", []
        if len(deps) != len(set(deps)):
            return False, f"workstream {wsid} has duplicate dependencies", []
        ac = w.get("acceptance_criteria", [])
        if not isinstance(ac, list) or not all(isinstance(a, str) and a for a in ac):
            return False, f"workstream {wsid} acceptance_criteria must be a list of strings", []
        ids.append(wsid)
        cleaned.append({"id": wsid, "title": title.strip(), "summary": summary.strip(), "depends_on": deps, "acceptance_criteria": ac})
    idset = set(ids)
    for w in cleaned:
        for d in w["depends_on"]:
            if d not in idset:
                return False, f"workstream {w['id']} depends on unknown {d}", []
            if d == w["id"]:
                return False, f"workstream {w['id']} cannot depend on itself", []
    # cycle detection
    graph = {w["id"]: list(w["depends_on"]) for w in cleaned}
    visiting: set[str] = set()
    visited: set[str] = set()

    def dfs(node: str) -> bool:
        if node in visiting:
            return False
        if node in visited:
            return True
        visiting.add(node)
        for dep in graph[node]:
            if not dfs(dep):
                return False
        visiting.remove(node)
        visited.add(node)
        return True

    for w in cleaned:
        if not dfs(w["id"]):
            return False, "workstream dependencies contain a cycle", []

    now = rt.now()
    with rt.db.tx() as conn:
        for w in cleaned:
            branch = f"factory/ticket-{ticket}/{w['id']}"
            if not WORKSTREAM_BRANCH_RE.match(branch):
                return False, f"invalid branch for {w['id']}", []
            rel = worktree_rel(ticket, w["id"])
            conn.execute(
                "INSERT INTO workstreams(ticket, id, title, summary, depends_on_json, branch, worktree, base_sha, "
                "state, created_at, updated_at) VALUES (?,?,?,?,?,?,?,NULL,'planned',?,?)",
                (
                    ticket,
                    w["id"],
                    w["title"],
                    w["summary"],
                    json.dumps(w["depends_on"]),
                    branch,
                    rel,
                    now,
                    now,
                ),
            )
            rt.db.set_meta(f"workstream_acceptance:{ticket}:{w['id']}", w["acceptance_criteria"], conn)
    return True, None, cleaned


def validation_pr_text(rt: Runtime, ticket: int, ws: dict[str, Any]) -> str:
    sha = ws.get("candidate_sha")
    if not sha:
        return "_Pending: no accepted commit._"
    gates = [g for g in rt.db.list_gates(ticket, ws["id"]) if g["kind"] == "validation" and g["commit_sha"] == sha]
    if not gates:
        return f"- Commit `{sha}`: pending."
    gate = gates[-1]
    if gate["passed"]:
        try:
            cmds = json.loads(gate["commands_json"] or "[]")
        except ValueError:
            cmds = []
        parts = [f"command `{c.get('name', 'cmd')}` exit {c.get('exit_code')}" for c in cmds]
        detail = ", ".join(parts) if parts else "all commands exited 0"
        return f"- Commit `{sha}`: runtime gate PASS, {detail}."
    reason = gate["reason"] or "failed"
    return f"- Commit `{sha}`: runtime gate FAIL ({strip_untrusted(reason)})."


def review_pr_text(rt: Runtime, ticket: int, ws: dict[str, Any]) -> str:
    sha = ws.get("candidate_sha")
    if not sha:
        return "_Pending: no accepted commit._"
    if ws.get("review_sha") != sha or not ws.get("review_verdict"):
        gates = [g for g in rt.db.list_gates(ticket, ws["id"]) if g["kind"] == "review" and g["commit_sha"] == sha]
        if not gates:
            return f"Pending review at `{sha}`."
        verdict = gates[-1]["verdict"]
    else:
        verdict = ws["review_verdict"]
    if verdict == "clean":
        return f"CLEAN at `{sha}`."
    if verdict == "changes_requested":
        return f"CHANGES_REQUESTED at `{sha}`."
    return f"Pending review at `{sha}`."


def update_pr_body_for_workstream(rt: Runtime, ticket: int, wsid: str) -> int | None:
    ws = rt.db.get_workstream(ticket, wsid)
    if ws is None:
        return None
    ws = dict(ws)
    files = []
    if ws.get("base_sha") and ws.get("candidate_sha"):
        try:
            files = rt.git.diff_name_only(ws["base_sha"], ws["candidate_sha"], rt.repo)
        except Exception:
            files = []
    summary = rt.meta_get(f"impl_summary:{ticket}:{wsid}") or ws.get("summary") or ws.get("title") or wsid
    validation_line = validation_pr_text(rt, ticket, ws)
    review_line = review_pr_text(rt, ticket, ws)
    try:
        title, body = render_pr(
            rt,
            ticket,
            wsid,
            ws.get("title") or wsid,
            summary,
            files,
            validation_line,
            review_line,
        )
    except TemplateError as exc:
        record_comm_failure(rt, ticket, "pr", f"ticket-{ticket}:{wsid}", str(exc))
        return None
    pr_number = post_pr_body(
        rt,
        ticket=ticket,
        workstream_id=wsid,
        branch=ws["branch"],
        title=title,
        body=body,
    )
    if pr_number is not None:
        with rt.db.tx() as conn:
            conn.execute(
                "UPDATE workstreams SET pr_number=?, updated_at=? WHERE ticket=? AND id=?",
                (pr_number, rt.now(), ticket, wsid),
            )
    return pr_number
