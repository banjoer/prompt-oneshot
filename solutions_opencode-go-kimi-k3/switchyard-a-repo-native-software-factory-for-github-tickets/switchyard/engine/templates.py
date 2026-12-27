"""Validated runtime template rendering and idempotent outbound delivery."""
from __future__ import annotations

import json
import re
from typing import Any

from ..config import TEMPLATE_REQUIREMENTS, validate_template_structure
from ..ids import sha256_hex
from .context import Runtime
from .events import add_event


class TemplateError(ValueError):
    pass


class DeliveryConflict(RuntimeError):
    pass


PLACEHOLDER_RE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")


def strip_untrusted(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    text = text.replace("<!-- switchyard:", "")
    return text


def make_marker(kind: str, key: str) -> str:
    return f"<!-- switchyard:{kind}:{key} -->"


def _fill(template: str, values: dict[str, str]) -> str:
    def repl(m: re.Match) -> str:
        name = m.group(1).strip()
        if name not in values:
            raise TemplateError(f"unresolved placeholder {name}")
        return str(values[name])

    out = PLACEHOLDER_RE.sub(repl, template)
    if "{{" in out or "}}" in out:
        raise TemplateError("unresolved placeholder braces in rendered template")
    return out


def _insert_marker(body: str, marker: str, after_front_matter: bool) -> str:
    if not after_front_matter:
        return marker + "\n" + body
    lines = body.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise TemplateError("PR template missing front matter start")
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        raise TemplateError("PR template front matter not closed")
    lines.insert(end_idx + 1, marker + "\n")
    return "".join(lines)


def _bullets(items: list[str], empty: str = "_None._") -> str:
    if not items:
        return empty
    return "\n".join(f"- {x}" for x in items)


def _nonempty_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [strip_untrusted(x) for x in value if isinstance(x, str) and x.strip()]


def render_breakdown(rt: Runtime, ticket: int, issue_rev: str, version: int, result: dict[str, Any]) -> str:
    template = rt.read_template("breakdown-comment")
    errs = validate_template_structure("breakdown-comment", template, rt.reply_prefix)
    if errs:
        raise TemplateError("; ".join(errs))
    summary = strip_untrusted(result.get("summary", "")).strip()
    criteria = _nonempty_list(result.get("acceptance_criteria"))
    risks = _nonempty_list(result.get("risks"))
    questions = _nonempty_list(result.get("open_questions"))
    ready = result.get("ready")
    if not summary:
        raise TemplateError("breakdown summary is empty")
    if not criteria:
        raise TemplateError("breakdown needs at least one acceptance criterion")
    if ready is True and questions:
        raise TemplateError("ready breakdown cannot have open questions")
    if ready is False and not questions:
        raise TemplateError("not-ready breakdown needs an open question")
    body = _fill(
        template,
        {
            "summary": summary,
            "acceptance_criteria": _bullets(criteria),
            "risks": _bullets(risks),
            "open_questions": _bullets(questions),
        },
    )
    key = f"ticket-{ticket}:{issue_rev}:v{version}"
    body = _insert_marker(body, make_marker("breakdown", key), False)
    for heading in TEMPLATE_REQUIREMENTS["breakdown-comment"]["headings"]:
        if heading not in body.splitlines():
            raise TemplateError(f"rendered breakdown missing {heading}")
    return body


def render_pr(
    rt: Runtime,
    ticket: int,
    workstream_id: str,
    workstream_title: str,
    summary: str,
    files_changed: list[str],
    validation_text: str,
    review_text: str,
) -> tuple[str, str]:
    template = rt.read_template("pr")
    errs = validate_template_structure("pr", template, rt.reply_prefix)
    if errs:
        raise TemplateError("; ".join(errs))
    summary_s = strip_untrusted(summary).strip()
    title_s = f"switchyard: #{ticket} {workstream_id} — {strip_untrusted(workstream_title).strip()}"
    files = [strip_untrusted(f) for f in files_changed if isinstance(f, str) and f]
    if not summary_s:
        raise TemplateError("PR summary empty")
    # PASS/CLEAN statements are authoritative facts, not caller-provided prose.
    # A caller may only render them when a gate at the current candidate proves them.
    ws = rt.db.get_workstream(ticket, workstream_id)
    candidate = ws["candidate_sha"] if ws is not None else None
    if re.search(r"\bPASS\b", validation_text, re.IGNORECASE):
        proven = bool(candidate) and any(
            g["kind"] == "validation" and g["commit_sha"] == candidate and g["passed"] == 1 and g["verdict"] == "pass"
            for g in rt.db.list_gates(ticket, workstream_id)
        )
        if not proven:
            raise TemplateError("PR cannot claim PASS without a passed validation gate at the candidate")
    if re.search(r"\bCLEAN\b", review_text, re.IGNORECASE):
        proven = bool(candidate) and any(
            g["kind"] == "review" and g["commit_sha"] == candidate and g["passed"] == 1 and g["verdict"] == "clean"
            for g in rt.db.list_gates(ticket, workstream_id)
        )
        if not proven:
            raise TemplateError("PR cannot claim CLEAN without a clean review gate at the candidate")
    if not files:
        files_text = "_None._"
    else:
        files_text = "- " + ", ".join(f"`{f}`" for f in files)
    values = {
        "title": title_s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " "),
        "summary": summary_s,
        "ticket": f"#{ticket}",
        "workstream": f"`{workstream_id}` — {strip_untrusted(workstream_title)}",
        "changes": files_text,
        "validation": validation_text,
        "review": review_text,
    }
    body = _fill(template, values)
    key = f"ticket-{ticket}:{workstream_id}"
    body = _insert_marker(body, make_marker("pr", key), True)
    for heading in TEMPLATE_REQUIREMENTS["pr"]["headings"]:
        if heading not in body.splitlines():
            raise TemplateError(f"rendered PR missing {heading}")
    return title_s, body


def render_review(
    rt: Runtime,
    ticket: int,
    workstream_id: str,
    commit: str,
    verdict: str,
    blocking: list[dict[str, Any]],
    non_blocking: list[dict[str, Any]],
    evidence: list[str],
    required_action: str | None,
) -> str:
    template = rt.read_template("review")
    errs = validate_template_structure("review", template, rt.reply_prefix)
    if errs:
        raise TemplateError("; ".join(errs))
    if verdict not in ("clean", "changes_requested"):
        raise TemplateError("invalid review verdict")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise TemplateError("review commit must be 40 lowercase hex characters")
    blocking = blocking or []
    non_blocking = non_blocking or []
    if verdict == "clean":
        if blocking:
            raise TemplateError("clean review cannot have blocking findings")
        if required_action not in (None, ""):
            raise TemplateError("clean review cannot have a required action")
    else:
        if not blocking:
            raise TemplateError("changes_requested needs at least one blocking finding")
        if not isinstance(required_action, str) or not required_action.strip():
            raise TemplateError("changes_requested needs required_action")
    ev = _nonempty_list(evidence)
    if not ev:
        raise TemplateError("review evidence is empty")

    def fmt_findings(items: list[dict[str, Any]]) -> str:
        if not items:
            return "_None._"
        lines = []
        for f in items:
            if not isinstance(f, dict):
                raise TemplateError("invalid finding")
            title = strip_untrusted(f.get("title", "")).strip()
            detail = strip_untrusted(f.get("detail", "")).strip()
            if not title or not detail:
                raise TemplateError("finding missing title/detail")
            loc = ""
            if f.get("file"):
                loc = f" ({strip_untrusted(f.get('file'))}"
                if f.get("line") is not None:
                    loc += f":{f.get('line')}"
                loc += ")"
            lines.append(f"- **{title}**{loc}: {detail}")
        return "\n".join(lines)

    values = {
        "verdict": "CLEAN" if verdict == "clean" else "CHANGES_REQUESTED",
        "commit": strip_untrusted(commit),
        "blocking": fmt_findings(blocking),
        "non_blocking": fmt_findings(non_blocking),
        "evidence": "\n".join(f"- {e}" for e in ev),
        "required_action": (
            strip_untrusted(required_action).strip() if verdict == "changes_requested" else "_None._"
        ),
    }
    body = _fill(template, values)
    key = f"ticket-{ticket}:{workstream_id}:{commit}"
    body = _insert_marker(body, make_marker("review", key), False)
    for heading in TEMPLATE_REQUIREMENTS["review"]["headings"]:
        if heading not in body.splitlines():
            raise TemplateError(f"rendered review missing {heading}")
    if "**Verdict:** CLEAN" in body and blocking:
        raise TemplateError("verdict contradicts findings")
    return body


def render_human_question(rt: Runtime, question: str, idempotency_key: str) -> str:
    template = rt.read_template("human-question")
    errs = validate_template_structure("human-question", template, rt.reply_prefix)
    if errs:
        raise TemplateError("; ".join(errs))
    q = strip_untrusted(question).strip()
    if not q or len(q) > 2000:
        raise TemplateError("question must be 1-2000 chars")
    body = _fill(template, {"question": q})
    if rt.reply_prefix not in body:
        raise TemplateError("human-question missing reply prefix instruction")
    body = _insert_marker(body, make_marker("question", idempotency_key), False)
    if "## Question" not in body.splitlines():
        raise TemplateError("rendered question missing heading")
    return body


def render_status_comment(rt: Runtime, summary: str, idempotency_key: str) -> str:
    template = rt.read_template("status-comment")
    errs = validate_template_structure("status-comment", template, rt.reply_prefix)
    if errs:
        raise TemplateError("; ".join(errs))
    s = strip_untrusted(summary).strip()
    if not s:
        raise TemplateError("status summary is empty")
    body = _fill(template, {"summary": s})
    if rt.reply_prefix not in body:
        raise TemplateError("status-comment missing reply prefix instruction")
    body = _insert_marker(body, make_marker("status", idempotency_key), False)
    if "## Status" not in body.splitlines():
        raise TemplateError("rendered status missing heading")
    return body


# -- delivery helpers ---------------------------------------------------
def _get_delivery(rt: Runtime, key: str) -> dict[str, Any] | None:
    with rt.db.read() as conn:
        row = conn.execute("SELECT * FROM deliveries WHERE idempotency_key=?", (key,)).fetchone()
        return dict(row) if row else None


def _save_delivery(
    rt: Runtime,
    key: str,
    kind: str,
    ticket: int | None,
    target: str,
    body_sha: str,
    state: str,
    remote_id: str | None = None,
    error: str | None = None,
    inc_attempts: bool = False,
) -> None:
    now = rt.now()
    with rt.db.tx() as conn:
        row = conn.execute("SELECT attempts FROM deliveries WHERE idempotency_key=?", (key,)).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO deliveries(idempotency_key, kind, ticket, target, body_sha, remote_id, state, attempts, "
                "last_error, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (key, kind, ticket, target, body_sha, remote_id, state, 1 if inc_attempts else 0, error, now, now),
            )
        else:
            attempts = row["attempts"] + (1 if inc_attempts else 0)
            conn.execute(
                "UPDATE deliveries SET body_sha=?, remote_id=COALESCE(?, remote_id), state=?, attempts=?, "
                "last_error=?, updated_at=? WHERE idempotency_key=?",
                (body_sha, remote_id, state, attempts, error, now, key),
            )


def record_comm_failure(rt: Runtime, ticket: int, template_name: str, key: str, reason: str) -> None:
    add_event(
        rt,
        f"communication_failed:{template_name}:{key}",
        ticket,
        "internal",
        "communication_failed",
        {"template": template_name, "key": key, "reason": reason},
    )
    rt.log(ticket, "communication_failed", f"{template_name} communication failed: {reason}", {"key": key})


def post_issue_comment(
    rt: Runtime,
    *,
    ticket: int,
    template_name: str,
    marker_kind: str,
    marker_key: str,
    body: str,
    delivery_key: str,
) -> str | None:
    """Post a managed issue comment exactly once per marker/content.

    Returns the remote comment id, or None when suppressed (conflict/failure).
    """
    body_sha = sha256_hex(body)
    marker = make_marker(marker_kind, marker_key)
    existing = _get_delivery(rt, delivery_key)
    if existing is not None:
        if existing["remote_id"] and existing["state"] == "posted":
            if existing["body_sha"] == body_sha:
                return str(existing["remote_id"])
            rt.log(
                ticket,
                "delivery_conflict",
                f"marker hit with different content for {delivery_key}",
                {"delivery": delivery_key, "kind": "comment"},
            )
            return None
        if existing["state"] == "conflict":
            return None
    # Always look up the marker on the remote before creating.
    try:
        comments = rt.gh.issue_comments(ticket)
    except Exception as exc:
        _save_delivery(rt, delivery_key, template_name, ticket, f"issue:{ticket}", body_sha, "pending", error=str(exc))
        raise
    for c in comments:
        cbody = c.get("body") if isinstance(c, dict) else None
        if isinstance(cbody, str) and marker in cbody:
            remote_id = str(c.get("id")) if c.get("id") is not None else None
            if cbody == body:
                _save_delivery(rt, delivery_key, template_name, ticket, f"issue:{ticket}", body_sha, "posted", remote_id=remote_id)
                return remote_id
            _save_delivery(
                rt, delivery_key, template_name, ticket, f"issue:{ticket}", body_sha, "conflict",
                remote_id=remote_id, error="marker hit with different content",
            )
            rt.log(
                ticket,
                "delivery_conflict",
                f"marker hit with different content for {delivery_key}",
                {"delivery": delivery_key, "kind": "comment", "remote_id": remote_id},
            )
            return None
    _save_delivery(rt, delivery_key, template_name, ticket, f"issue:{ticket}", body_sha, "pending", inc_attempts=True)
    try:
        data = rt.gh.create_issue_comment(ticket, body)
    except Exception as exc:
        _save_delivery(rt, delivery_key, template_name, ticket, f"issue:{ticket}", body_sha, "pending", error=str(exc), inc_attempts=True)
        rt.log(ticket, "delivery_failed", f"comment post failed: {exc}", {"delivery": delivery_key})
        return None
    remote_id = str(data.get("id")) if data.get("id") is not None else None
    _save_delivery(rt, delivery_key, template_name, ticket, f"issue:{ticket}", body_sha, "posted", remote_id=remote_id)
    rt.log(ticket, "comment_posted", f"posted {template_name} comment {remote_id}", {"delivery": delivery_key, "remote_id": remote_id})
    return remote_id


def _pr_seen_key(view: dict[str, Any]) -> str:
    state = str(view.get("state") or "OPEN").upper()
    mc = view.get("mergeCommit")
    merge_sha = ""
    if isinstance(mc, dict):
        merge_sha = str(mc.get("oid") or mc.get("sha") or "")
    elif isinstance(mc, str):
        merge_sha = mc
    return f"{state}:{merge_sha}"


def post_pr_body(
    rt: Runtime,
    *,
    ticket: int,
    workstream_id: str,
    branch: str,
    title: str,
    body: str,
) -> int | None:
    delivery_key = f"pr:{ticket}:{workstream_id}"
    body_sha = sha256_hex(body)
    existing = _get_delivery(rt, delivery_key)
    try:
        pr = rt.gh.find_pr_by_head(branch)
    except Exception as exc:
        _save_delivery(rt, delivery_key, "pr", ticket, branch, body_sha, "pending", error=str(exc))
        return None
    if pr is not None:
        number = int(pr["number"])
        seen_key = f"pr_seen_state:{ticket}:{number}"
        if rt.meta_get(seen_key) is None:
            rt.meta_set(seen_key, _pr_seen_key(pr))
        if pr.get("body") == body:
            _save_delivery(rt, delivery_key, "pr", ticket, branch, body_sha, "posted", remote_id=str(number))
            return number
        try:
            updated = rt.gh.edit_pr_body(number, body)
        except Exception as exc:
            _save_delivery(rt, delivery_key, "pr", ticket, branch, body_sha, "pending", error=str(exc), inc_attempts=True)
            rt.log(ticket, "delivery_failed", f"PR body update failed: {exc}", {"delivery": delivery_key})
            return number
        _save_delivery(rt, delivery_key, "pr", ticket, branch, body_sha, "posted", remote_id=str(number))
        rt.log(ticket, "pr_updated", f"updated PR #{number} body", {"delivery": delivery_key})
        return number
    if existing is not None and existing["state"] == "conflict":
        return None
    _save_delivery(rt, delivery_key, "pr", ticket, branch, body_sha, "pending", inc_attempts=True)
    try:
        created = rt.gh.create_pr(rt.base_branch, branch, title, body)
    except Exception as exc:
        _save_delivery(rt, delivery_key, "pr", ticket, branch, body_sha, "pending", error=str(exc), inc_attempts=True)
        rt.log(ticket, "delivery_failed", f"PR create failed: {exc}", {"delivery": delivery_key})
        return None
    number = int(created["number"])
    rt.meta_set(f"pr_seen_state:{ticket}:{number}", _pr_seen_key(created))
    _save_delivery(rt, delivery_key, "pr", ticket, branch, body_sha, "posted", remote_id=str(number))
    rt.log(ticket, "pr_opened", f"opened PR #{number} for {workstream_id}", {"delivery": delivery_key, "pr": number})
    return number


def post_review(
    rt: Runtime,
    *,
    ticket: int,
    workstream_id: str,
    pr_number: int,
    commit_sha: str,
    body: str,
) -> str | None:
    delivery_key = f"review:{ticket}:{workstream_id}:{commit_sha}"
    body_sha = sha256_hex(body)
    marker = make_marker("review", f"ticket-{ticket}:{workstream_id}:{commit_sha}")
    existing = _get_delivery(rt, delivery_key)
    if existing is not None:
        if existing["state"] == "posted" and existing["remote_id"]:
            if existing["body_sha"] == body_sha:
                return str(existing["remote_id"])
            rt.log(ticket, "delivery_conflict", f"review marker conflict for {delivery_key}", {"delivery": delivery_key})
            return None
        if existing["state"] == "conflict":
            return None
    try:
        reviews = rt.gh.list_reviews(pr_number)
    except Exception as exc:
        _save_delivery(rt, delivery_key, "review", ticket, str(pr_number), body_sha, "pending", error=str(exc))
        return None
    for rev in reviews:
        rbody = rev.get("body") if isinstance(rev, dict) else None
        if isinstance(rbody, str) and marker in rbody:
            remote_id = str(rev.get("id")) if rev.get("id") is not None else None
            if rbody == body:
                _save_delivery(rt, delivery_key, "review", ticket, str(pr_number), body_sha, "posted", remote_id=remote_id)
                return remote_id
            _save_delivery(rt, delivery_key, "review", ticket, str(pr_number), body_sha, "conflict", remote_id=remote_id, error="marker hit with different content")
            rt.log(ticket, "delivery_conflict", f"review marker conflict for {delivery_key}", {"delivery": delivery_key})
            return None
    _save_delivery(rt, delivery_key, "review", ticket, str(pr_number), body_sha, "pending", inc_attempts=True)
    try:
        data = rt.gh.create_review(pr_number, commit_sha, body)
    except Exception as exc:
        _save_delivery(rt, delivery_key, "review", ticket, str(pr_number), body_sha, "pending", error=str(exc), inc_attempts=True)
        rt.log(ticket, "delivery_failed", f"review post failed: {exc}", {"delivery": delivery_key})
        return None
    remote_id = str(data.get("id")) if data.get("id") is not None else None
    _save_delivery(rt, delivery_key, "review", ticket, str(pr_number), body_sha, "posted", remote_id=remote_id)
    rt.log(ticket, "review_posted", f"posted review {remote_id} on PR #{pr_number}", {"delivery": delivery_key, "remote_id": remote_id})
    return remote_id
