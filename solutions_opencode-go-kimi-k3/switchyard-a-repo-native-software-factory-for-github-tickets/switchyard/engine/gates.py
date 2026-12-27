"""Authoritative validation commands, gate records and review posting."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from ..adapters.commands import run_process, truncate_bytes, validation_env
from ..ids import gate_id as make_gate_id
from .context import Runtime
from .templates import (
    TemplateError,
    post_review,
    record_comm_failure,
    render_review,
)

OUTPUT_LIMIT = 65536


def execute_validation_commands(
    rt: Runtime,
    ticket: int,
    wsid: str,
    sha: str,
    worktree: Path,
    abort_check=None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool, str | None]:
    env = validation_env(rt.env)
    meta_rows: list[dict[str, Any]] = []
    output_rows: list[dict[str, Any]] = []
    all_ok = True
    if abort_check is not None:
        why = abort_check()
        if why:
            return meta_rows, output_rows, False, why
    for cmd in rt.cfg.get("validation_commands", []):
        if abort_check is not None:
            why = abort_check()
            if why:
                return meta_rows, output_rows, False, why
        name = cmd["name"]
        argv = list(cmd["argv"])
        timeout = float(cmd.get("timeout_seconds", 120))
        res = run_process(argv, worktree, env=env, timeout=timeout)
        out_trunc, out_truncated, out_hash = truncate_bytes(res.stdout, OUTPUT_LIMIT)
        err_trunc, err_truncated, err_hash = truncate_bytes(res.stderr, OUTPUT_LIMIT)
        exit_code = res.returncode
        ok = exit_code == 0 and not res.timed_out
        if not ok:
            all_ok = False
        m = {
            "name": name,
            "argv": argv,
            "exit_code": exit_code,
            "timed_out": bool(res.timed_out),
            "stdout_sha256": out_hash,
            "stderr_sha256": err_hash,
            "stdout_truncated": out_truncated,
            "stderr_truncated": err_truncated,
        }
        o = {
            "name": name,
            "exit_code": exit_code,
            "timed_out": bool(res.timed_out),
            "stdout": out_trunc.decode("utf-8", errors="replace"),
            "stderr": err_trunc.decode("utf-8", errors="replace"),
            "stdout_sha256": out_hash,
            "stderr_sha256": err_hash,
            "stdout_bytes": len(res.stdout),
            "stderr_bytes": len(res.stderr),
            "stdout_truncated": out_truncated,
            "stderr_truncated": err_truncated,
        }
        meta_rows.append(m)
        output_rows.append(o)
    # Persist a readable gate log (excerpts only, 0600).
    try:
        lines = [f"gate validation ticket={ticket} workstream={wsid} commit={sha}"]
        for m, o in zip(meta_rows, output_rows):
            lines.append(f"$ {' '.join(m['argv'])}  # exit={m['exit_code']} timed_out={m['timed_out']}")
            if o["stdout"]:
                lines.append("--- stdout ---")
                lines.append(o["stdout"])
            if o["stderr"]:
                lines.append("--- stderr ---")
                lines.append(o["stderr"])
        rt.db.write_log(f"gate-ticket-{ticket}-{wsid}-{sha[:12]}-validation.log", "\n".join(lines) + "\n")
    except Exception:
        pass
    return meta_rows, output_rows, all_ok, None


def command_logs_prompt(meta_rows: list[dict[str, Any]], output_rows: list[dict[str, Any]]) -> str:
    out = []
    for m, o in zip(meta_rows, output_rows):
        out.append(
            f"command={m['name']} argv={json.dumps(m['argv'])} exit_code={m['exit_code']} "
            f"timed_out={m['timed_out']} stdout_sha256={m['stdout_sha256']} stderr_sha256={m['stderr_sha256']}"
        )
        if o["stdout"]:
            out.append("stdout:\n" + o["stdout"][:4000])
        if o["stderr"]:
            out.append("stderr:\n" + o["stderr"][:4000])
    return "\n".join(out)


def validate_validation_envelope_fields(env: dict[str, Any]) -> tuple[bool, str | None]:
    expected = {"role", "workstream_id", "commit", "verdict", "findings", "evidence"}
    if set(env) != expected:
        return False, f"validation envelope fields mismatch: {sorted(set(env) ^ expected)}"
    if env.get("role") != "validation":
        return False, "wrong role"
    if not isinstance(env.get("workstream_id"), str) or not env["workstream_id"]:
        return False, "workstream_id missing"
    commit = env.get("commit")
    if not isinstance(commit, str) or len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit):
        return False, "commit must be 40-hex"
    verdict = env.get("verdict")
    if verdict not in ("pass", "fail"):
        return False, "verdict must be pass or fail"
    findings = env.get("findings")
    if not isinstance(findings, list):
        return False, "findings must be a list"
    blocking = 0
    for f in findings:
        if not isinstance(f, dict) or set(f) != {"severity", "title", "detail"}:
            return False, "finding fields must be severity,title,detail"
        if f.get("severity") not in ("blocking", "non_blocking", "info"):
            return False, "invalid finding severity"
        if not isinstance(f.get("title"), str) or not f["title"].strip():
            return False, "finding title empty"
        if not isinstance(f.get("detail"), str) or not f["detail"].strip():
            return False, "finding detail empty"
        if f.get("severity") == "blocking":
            blocking += 1
    evidence = env.get("evidence")
    if not isinstance(evidence, list) or not evidence or not all(isinstance(e, str) and e.strip() for e in evidence):
        return False, "evidence must be non-empty"
    if verdict == "pass" and blocking:
        return False, "pass verdict cannot have blocking findings"
    if verdict == "fail" and blocking < 1:
        return False, "fail verdict needs a blocking finding"
    return True, None


def validate_review_envelope_fields(env: dict[str, Any]) -> tuple[bool, str | None]:
    expected = {
        "role",
        "workstream_id",
        "commit",
        "verdict",
        "blocking_findings",
        "non_blocking_findings",
        "evidence",
        "required_action",
    }
    if set(env) != expected:
        return False, f"review envelope fields mismatch: {sorted(set(env) ^ expected)}"
    if env.get("role") != "code-review":
        return False, "wrong role"
    if not isinstance(env.get("workstream_id"), str) or not env["workstream_id"]:
        return False, "workstream_id missing"
    commit = env.get("commit")
    if not isinstance(commit, str) or len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit):
        return False, "commit must be 40-hex"
    verdict = env.get("verdict")
    if verdict not in ("clean", "changes_requested"):
        return False, "verdict must be clean or changes_requested"
    for key in ("blocking_findings", "non_blocking_findings"):
        items = env.get(key)
        if not isinstance(items, list):
            return False, f"{key} must be a list"
        for f in items:
            if not isinstance(f, dict):
                return False, f"{key} item must be an object"
            if set(f) - {"title", "detail", "file", "line"}:
                return False, f"{key} item has unknown fields"
            if set(f) < {"title", "detail"}:
                return False, f"{key} item needs title and detail"
            if not isinstance(f.get("title"), str) or not f["title"].strip():
                return False, "finding title empty"
            if not isinstance(f.get("detail"), str) or not f["detail"].strip():
                return False, "finding detail empty"
            if "file" in f and (not isinstance(f["file"], str) or not f["file"]):
                return False, "finding file invalid"
            if "line" in f and (isinstance(f["line"], bool) or not isinstance(f["line"], int) or f["line"] < 1):
                return False, "finding line invalid"
    ev = env.get("evidence")
    if not isinstance(ev, list) or not ev or not all(isinstance(e, str) and e.strip() for e in ev):
        return False, "evidence must be non-empty"
    blocking = env["blocking_findings"]
    action = env.get("required_action")
    if verdict == "clean":
        if blocking:
            return False, "clean review cannot have blocking findings"
        if action not in (None, ""):
            return False, "clean review requires null/empty required_action"
    else:
        if len(blocking) < 1:
            return False, "changes_requested needs at least one blocking finding"
        if not isinstance(action, str) or not action.strip():
            return False, "changes_requested needs required_action"
    return True, None


def record_gate(
    rt: Runtime,
    *,
    ticket: int,
    workstream_id: str,
    kind: str,
    commit_sha: str,
    passed: bool,
    verdict: str | None,
    reason: str | None,
    commands: list[dict[str, Any]] | None = None,
    output: Any = None,
    worker_run_id: str | None = None,
) -> str:
    gid = make_gate_id()
    now = rt.now()
    with rt.db.tx() as conn:
        conn.execute(
            "INSERT INTO gates(id, ticket, workstream_id, kind, commit_sha, passed, verdict, reason, commands_json, "
            "output_json, worker_run_id, created_at, completed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                gid,
                ticket,
                workstream_id,
                kind,
                commit_sha,
                1 if passed else 0,
                verdict,
                reason,
                json.dumps(commands or [], sort_keys=True),
                json.dumps(output, sort_keys=True) if output is not None else None,
                worker_run_id,
                now,
                now,
            ),
        )
    rt.log(
        ticket,
        "gate",
        f"{kind} gate for {workstream_id} at {commit_sha[:12]}: {'PASS' if passed else 'FAIL'} {verdict or reason or ''}".strip(),
        {"gate": gid, "kind": kind, "workstream": workstream_id, "commit": commit_sha, "passed": passed, "verdict": verdict, "reason": reason},
    )
    return gid


def render_and_post_review(rt: Runtime, ticket: int, workstream_id: str, pr_number: int | None, env: dict[str, Any]) -> str | None:
    commit = env["commit"]
    try:
        body = render_review(
            rt,
            ticket,
            workstream_id,
            commit,
            env["verdict"],
            env.get("blocking_findings", []),
            env.get("non_blocking_findings", []),
            env.get("evidence", []),
            env.get("required_action"),
        )
    except TemplateError as exc:
        record_comm_failure(rt, ticket, "review", f"ticket-{ticket}:{workstream_id}:{commit}", str(exc))
        return None
    if pr_number is None:
        ws = rt.db.get_workstream(ticket, workstream_id)
        pr_number = ws["pr_number"] if ws else None
    if pr_number is None:
        record_comm_failure(rt, ticket, "review", f"ticket-{ticket}:{workstream_id}:{commit}", "no PR number")
        return None
    return post_review(
        rt,
        ticket=ticket,
        workstream_id=workstream_id,
        pr_number=int(pr_number),
        commit_sha=commit,
        body=body,
    )
