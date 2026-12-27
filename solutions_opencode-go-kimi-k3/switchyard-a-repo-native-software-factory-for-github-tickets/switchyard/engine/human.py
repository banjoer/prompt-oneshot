"""Managed questions, human replies, labels, escalation, cancel and pause."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..config import MANAGED_LABELS
from ..ids import question_id as make_question_id
from .context import Runtime
from .events import add_event
from .templates import (
    TemplateError,
    post_issue_comment,
    record_comm_failure,
    render_human_question,
    render_status_comment,
)


def normalize_question(text: str) -> str:
    return " ".join(str(text).split()).strip().lower()


def current_labels(rt: Runtime, ticket: int) -> list[str]:
    with rt.db.read() as conn:
        row = conn.execute("SELECT labels_json FROM tickets WHERE number=?", (ticket,)).fetchone()
    if row is None:
        return []
    try:
        vals = json.loads(row["labels_json"] or "[]")
        return [v for v in vals if isinstance(v, str)]
    except ValueError:
        return []


def _store_labels(rt: Runtime, ticket: int, labels: list[str], conn=None) -> None:
    own = conn is None
    conn = conn or rt.db.connect()
    try:
        conn.execute(
            "UPDATE tickets SET labels_json=?, updated_at=? WHERE number=?",
            (json.dumps(labels), rt.now(), ticket),
        )
        issue = rt.db.get_issue(ticket, conn)
        if issue:
            issue["labels"] = labels
            rt.db.put_issue(ticket, issue, conn)
        if own:
            conn.commit()
    finally:
        if own:
            conn.close()


def apply_symbolic_labels(
    rt: Runtime,
    ticket: int,
    *,
    add: list[str] | None = None,
    remove: list[str] | None = None,
    reason: str = "",
    silent_failure: bool = False,
) -> bool:
    add = list(add or [])
    remove = list(remove or [])
    for name in add + remove:
        if name not in MANAGED_LABELS:
            raise ValueError(f"unknown managed label {name}")
    current = current_labels(rt, ticket)
    desired = set(current)
    for name in add:
        desired.add(rt.label(name))
    for name in remove:
        desired.discard(rt.label(name))
    # Keep deterministic order: trigger, working, needs_human, blocked, pr_ready, done order first
    order = {rt.label(k): i for i, k in enumerate(MANAGED_LABELS)}
    desired_list = sorted(desired, key=lambda x: (order.get(x, 999), x))
    to_add = [lbl for lbl in desired_list if lbl not in current]
    to_remove = [lbl for lbl in current if lbl not in desired]
    if not to_add and not to_remove:
        return False
    try:
        rt.gh.edit_labels(ticket, to_add, to_remove)
    except Exception as exc:
        rt.log(ticket, "label_failed", f"label edit failed: {exc}", {"add": to_add, "remove": to_remove})
        if silent_failure:
            return False
        return False
    _store_labels(rt, ticket, desired_list)
    rt.log(ticket, "labels", f"labels updated: +{to_add} -{to_remove}", {"add": to_add, "remove": to_remove, "reason": reason})
    return True


def ask_question(rt: Runtime, ticket: int, body: str, reason: str = "") -> tuple[dict[str, Any] | None, str]:
    body = str(body).strip()
    if not body:
        return None, "empty_question"
    norm = normalize_question(body)
    with rt.db.read() as conn:
        row = conn.execute("SELECT * FROM questions WHERE ticket=? AND state='open'", (ticket,)).fetchone()
    if row is not None:
        existing = dict(row)
        if normalize_question(existing["body"]) == norm:
            rt.log(ticket, "question_reused", "same managed question already open", {"question": existing["id"]})
            return existing, "reused"
        rt.log(ticket, "question_refused", "different question refused: question_open", {"reason": "question_open"})
        return None, "question_open"
    qid = make_question_id()
    key = f"ticket-{ticket}:{qid}"
    try:
        rendered = render_human_question(rt, body, key)
    except TemplateError as exc:
        record_comm_failure(rt, ticket, "human-question", key, str(exc))
        return None, "render_failed"
    now = rt.now()
    with rt.db.tx() as conn:
        conn.execute(
            "INSERT INTO questions(id, ticket, body, comment_key, state, asked_at) VALUES (?,?,?,?, 'open', ?)",
            (qid, ticket, body, key, now),
        )
        conn.execute(
            "UPDATE tickets SET state='needs_human', updated_at=? WHERE number=?",
            (now, ticket),
        )
    apply_symbolic_labels(rt, ticket, add=["needs_human"], remove=["working"], reason=reason or "human question")
    post_issue_comment(
        rt,
        ticket=ticket,
        template_name="human-question",
        marker_kind="question",
        marker_key=key,
        body=rendered,
        delivery_key=f"question:{key}",
    )
    rt.log(ticket, "ask_human", f"opened managed question {qid}", {"question": qid, "reason": reason})
    qrow = dict(rt.db.list_questions(ticket=ticket, state="open")[0]) if rt.db.list_questions(ticket=ticket, state="open") else None
    return qrow, "opened"


def workstream_after_block_answer(rt: Runtime, ticket: int) -> None:
    with rt.db.tx() as conn:
        rows = list(
            conn.execute(
                "SELECT * FROM workstreams WHERE ticket=? AND state='implementation_blocked'", (ticket,)
            ).fetchall()
        )
        for row in rows:
            new_state = "rework_needed" if row["candidate_sha"] else "planned"
            conn.execute(
                "UPDATE workstreams SET state=?, updated_at=? WHERE ticket=? AND id=?",
                (new_state, rt.now(), ticket, row["id"]),
            )
            rt.db.timeline(
                ticket, "workstream_resumed", "runtime",
                f"{row['id']} -> {new_state} after answer",
                {"workstream": row["id"]}, at=rt.now(), conn=conn,
            )


def resolve_open_question(rt: Runtime, ticket: int, comment_id: Any, reply_text: str) -> dict[str, Any] | None:
    now = rt.now()
    with rt.db.tx() as conn:
        q = conn.execute("SELECT * FROM questions WHERE ticket=? AND state='open'", (ticket,)).fetchone()
        if q is None:
            return None
        conn.execute(
            "UPDATE questions SET state='answered', answered_at=?, answer_comment_id=? WHERE id=?",
            (now, str(comment_id) if comment_id is not None else None, q["id"]),
        )
        conn.execute(
            "UPDATE tickets SET state=CASE WHEN state='needs_human' THEN 'active' ELSE state END, updated_at=? WHERE number=?",
            (now, ticket),
        )
        out = dict(q)
    apply_symbolic_labels(rt, ticket, add=["working"], remove=["needs_human", "blocked"], reason="human reply")
    workstream_after_block_answer(rt, ticket)
    rt.log(ticket, "question_answered", f"question {out['id']} answered", {"question": out["id"], "reply": reply_text[:200]})
    return out


def is_runtime_comment(rt: Runtime, comment: dict[str, Any]) -> bool:
    body = comment.get("body")
    if isinstance(body, str) and "<!-- switchyard:" in body:
        return True
    cid = comment.get("id")
    if cid is None:
        return False
    with rt.db.read() as conn:
        row = conn.execute(
            "SELECT 1 FROM deliveries WHERE remote_id=? AND kind IN ('breakdown-comment','human-question','status-comment') LIMIT 1",
            (str(cid),),
        ).fetchone()
    return row is not None


def relevant_reply_text(rt: Runtime, body: Any) -> str | None:
    if not isinstance(body, str):
        return None
    prefix = rt.reply_prefix
    if not body.startswith(prefix):
        return None
    rest = body[len(prefix) :]
    if not rest or not rest[0].isspace():
        return None
    text = rest.strip()
    if not text:
        return None
    return text


def _human_reply_event(rt: Runtime, ticket: int, comment: dict[str, Any], text: str) -> None:
    add_event(
        rt,
        f"human_reply:{ticket}:{comment.get('id')}",
        ticket,
        "github",
        "human_reply",
        {
            "comment_id": comment.get("id"),
            "author": (comment.get("author") or {}).get("login") if isinstance(comment.get("author"), dict) else None,
            "text": text[:2000],
        },
    )


def handle_issue_comment(rt: Runtime, ticket: int, comment: dict[str, Any]) -> None:
    if is_runtime_comment(rt, comment):
        return
    cid = comment.get("id")
    author = None
    if isinstance(comment.get("author"), dict):
        author = comment["author"].get("login")
    elif isinstance(comment.get("user"), dict):
        author = comment["user"].get("login")
    add_event(
        rt,
        f"issue_comment:{ticket}:{cid}",
        ticket,
        "github",
        "issue_comment",
        {
            "comment_id": cid,
            "author": author,
            "body": (comment.get("body") or "")[:4000],
            "created_at": comment.get("createdAt") or comment.get("created_at"),
        },
    )
    text = relevant_reply_text(rt, comment.get("body"))
    if text is None:
        return
    lower = text.strip().lower()
    with rt.db.read() as conn:
        row = conn.execute("SELECT * FROM tickets WHERE number=?", (ticket,)).fetchone()
    state = row["state"] if row else "active"
    if lower == "cancel":
        rt.log(ticket, "human_reply", "human reply requested cancel", {"text": text[:200]})
        cancel_ticket(rt, ticket, "human reply cancel")
        return
    if state == "stopped":
        if lower != "resume":
            rt.log(ticket, "human_reply_ignored", "stopped ticket requires resume", {"text": text[:200]})
            return
        with rt.db.tx() as conn:
            conn.execute("UPDATE tickets SET state='active', updated_at=? WHERE number=?", (rt.now(), ticket))
        apply_symbolic_labels(rt, ticket, add=["working"], remove=["blocked", "needs_human"], reason="human resume")
        _human_reply_event(rt, ticket, comment, text)
        rt.log(ticket, "human_resume", "ticket resumed from stopped", {"text": text[:200]})
        return
    if state == "blocked":
        if lower != "resume":
            rt.log(ticket, "human_reply_ignored", "blocked ticket requires resume", {"text": text[:200]})
            return
        with rt.db.tx() as conn:
            conn.execute("UPDATE tickets SET state='active', updated_at=? WHERE number=?", (rt.now(), ticket))
        apply_symbolic_labels(rt, ticket, add=["working"], remove=["blocked", "needs_human"], reason="human resume")
        _human_reply_event(rt, ticket, comment, text)
        rt.log(ticket, "human_resume", "ticket resumed from blocked", {"text": text[:200]})
        return
    if state == "parked":
        with rt.db.tx() as conn:
            conn.execute("UPDATE tickets SET state='active', updated_at=? WHERE number=?", (rt.now(), ticket))
        apply_symbolic_labels(rt, ticket, add=["working"], remove=["blocked", "needs_human"], reason="human reply")
        _human_reply_event(rt, ticket, comment, text)
        rt.log(ticket, "human_resume", "parked ticket resumed by relevant reply", {"text": text[:200]})
        return
    if state == "needs_human":
        resolved = resolve_open_question(rt, ticket, cid, text)
        if resolved is None:
            with rt.db.tx() as conn:
                conn.execute("UPDATE tickets SET state='active', updated_at=? WHERE number=? AND state='needs_human'", (rt.now(), ticket))
            apply_symbolic_labels(rt, ticket, add=["working"], remove=["needs_human"], reason="human reply")
        _human_reply_event(rt, ticket, comment, text)
        return
    # Active ticket: still record the relevant human reply so a dispatcher can use it.
    _human_reply_event(rt, ticket, comment, text)


def apply_escalation(rt: Runtime, ticket: int, incident_key: str, reason: str) -> str:
    dedupe = f"escalation:{ticket}:{incident_key}"
    with rt.db.read() as conn:
        exists = conn.execute("SELECT 1 FROM timeline WHERE dedupe_key=?", (dedupe,)).fetchone()
    if exists is not None:
        return "already_applied"
    pref = rt.cfg["escalation_preference"]
    if pref == "ask":
        question = f"Switchyard needs a human decision: {reason}"
        _q, status = ask_question(rt, ticket, question, reason=reason)
        rt.log(ticket, "escalation", f"escalation ask: {reason}", {"preference": "ask", "reason": reason, "question_status": status}, dedupe_key=dedupe)
        return f"ask:{status}"
    key = f"ticket-{ticket}:escalation:{incident_key}"
    try:
        rendered = render_status_comment(rt, f"Ticket #{ticket} paused: {reason}", key)
    except TemplateError as exc:
        record_comm_failure(rt, ticket, "status-comment", key, str(exc))
        return "render_failed"
    post_issue_comment(
        rt,
        ticket=ticket,
        template_name="status-comment",
        marker_kind="status",
        marker_key=key,
        body=rendered,
        delivery_key=f"status:{key}",
    )
    new_state = "parked" if pref == "park" else "stopped"
    with rt.db.tx() as conn:
        conn.execute("UPDATE tickets SET state=?, updated_at=? WHERE number=?", (new_state, rt.now(), ticket))
    apply_symbolic_labels(rt, ticket, add=["blocked"], remove=["working"], reason=f"escalation {pref}")
    rt.log(ticket, "escalation", f"escalation {pref}: {reason}", {"preference": pref, "reason": reason}, dedupe_key=dedupe)
    return pref


def cancel_ticket(rt: Runtime, ticket: int, reason: str = "") -> None:
    now = rt.now()
    with rt.db.tx() as conn:
        conn.execute(
            "UPDATE tickets SET cancel_requested=1, state='cancelled', updated_at=? WHERE number=?",
            (now, ticket),
        )
        conn.execute(
            "UPDATE events SET state='cancelled', processed_at=? WHERE ticket=? AND state='pending'",
            (now, ticket),
        )
        conn.execute(
            "UPDATE wakeups SET state='cancelled' WHERE ticket=? AND state='pending'",
            (ticket,),
        )
        conn.execute(
            "UPDATE questions SET state='closed' WHERE ticket=? AND state='open'",
            (ticket,),
        )
    try:
        apply_symbolic_labels(rt, ticket, remove=["working", "needs_human"], reason="cancel", silent_failure=True)
    except Exception:
        pass
    try:
        cdir = rt.factory_dir / "cancel"
        cdir.mkdir(parents=True, exist_ok=True)
        (cdir / f"ticket-{ticket}").write_text(json.dumps({"reason": reason, "at": now}, sort_keys=True), encoding="utf-8")
        os.chmod(cdir / f"ticket-{ticket}", 0o600)
    except Exception:
        pass
    rt.log(ticket, "cancel", f"ticket cancelled: {reason}", {"reason": reason})


def cancel_run(rt: Runtime, run_id: str, reason: str = "") -> bool:
    with rt.db.read() as conn:
        row = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
    if row is None:
        return False
    cdir = rt.factory_dir / "cancel"
    cdir.mkdir(parents=True, exist_ok=True)
    path = cdir / run_id
    path.write_text(json.dumps({"reason": reason, "at": rt.now(), "run_id": run_id}, sort_keys=True), encoding="utf-8")
    os.chmod(path, 0o600)
    with rt.db.tx() as conn:
        conn.execute(
            "UPDATE runs SET state='cancel_requested' WHERE id=? AND state='running'", (run_id,)
        )
    rt.log(row["ticket"], "cancel_run", f"run {run_id} cancellation requested", {"run": run_id, "reason": reason})
    return True


def pause_factory(rt: Runtime, reason: str = "") -> None:
    path = rt.factory_dir / "PAUSED"
    data = json.dumps({"reason": reason, "at": rt.now()}, sort_keys=True)
    tmp = path.with_name("PAUSED.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    rt.log(None, "pause", f"factory paused: {reason}", {"reason": reason})


def resume_factory(rt: Runtime, reason: str = "") -> bool:
    path = rt.factory_dir / "PAUSED"
    if path.exists():
        path.unlink()
        rt.log(None, "resume", f"factory resumed: {reason}", {"reason": reason})
        return True
    return False
