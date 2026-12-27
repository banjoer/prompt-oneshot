"""GitHub poll/sync: issues, comments, PR state/reviews/checks and triggers."""
from __future__ import annotations

import json
from typing import Any

from ..ids import issue_rev as make_issue_rev
from .context import Runtime
from .events import add_event
from .human import handle_issue_comment


def pr_state_key_from_view(view: dict[str, Any]) -> str:
    state = str(view.get("state") or "OPEN").upper()
    mc = view.get("mergeCommit")
    merge_sha = ""
    if isinstance(mc, dict):
        merge_sha = str(mc.get("oid") or mc.get("sha") or "")
    elif isinstance(mc, str):
        merge_sha = mc
    return f"{state}:{merge_sha}"


def sync_github(rt: Runtime) -> dict[str, Any]:
    """Poll open labelled issues and known PRs, synthesising deduped events."""
    summary = {"issues": 0, "comments": 0, "prs": 0, "reviews": 0, "checks": 0, "events": 0}
    now = rt.now()
    issues = rt.gh.list_open_issues(rt.trigger_label)
    for issue in issues:
        number = issue.get("number")
        if not isinstance(number, int):
            continue
        summary["issues"] += 1
        title = issue.get("title") or ""
        body = issue.get("body") or ""
        rev = make_issue_rev(title, body)
        labels = issue.get("labels") or []
        if not isinstance(labels, list):
            labels = []
        issue_meta = {
            "number": number,
            "title": title,
            "body": body,
            "author": issue.get("author") or {},
            "labels": labels,
            "state": issue.get("state") or "OPEN",
            "updatedAt": issue.get("updatedAt"),
        }
        with rt.db.read() as conn:
            trow = conn.execute("SELECT * FROM tickets WHERE number=?", (number,)).fetchone()
        if trow is None:
            with rt.db.tx() as conn:
                conn.execute(
                    "INSERT INTO tickets(number, state, issue_rev, labels_json, cancel_requested, created_at, updated_at) "
                    "VALUES (?, 'active', ?, ?, 0, ?, ?)",
                    (number, rev, json.dumps(labels), now, now),
                )
                rt.db.put_issue(number, issue_meta, conn)
            eid, created = add_event(
                rt,
                f"issue_new:{number}:{rt.trigger_label}",
                number,
                "github",
                "issue_new",
                {"number": number, "issue_rev": rev, "title": title[:4000]},
            )
            rt.log(number, "issue_seen", f"new issue #{number} with trigger label", {"issue_rev": rev})
            if created:
                summary["events"] += 1
        else:
            old_rev = trow["issue_rev"]
            with rt.db.tx() as conn:
                conn.execute(
                    "UPDATE tickets SET issue_rev=?, labels_json=?, updated_at=? WHERE number=?",
                    (rev, json.dumps(labels), now, number),
                )
                rt.db.put_issue(number, issue_meta, conn)
            if old_rev != rev:
                eid, created = add_event(
                    rt,
                    f"issue_updated:{number}:{rev}",
                    number,
                    "github",
                    "issue_updated",
                    {"number": number, "issue_rev": rev, "previous_issue_rev": old_rev},
                )
                rt.log(number, "issue_updated", f"issue #{number} changed to revision {rev}", {"previous": old_rev, "issue_rev": rev})
                if created:
                    summary["events"] += 1
        comments = issue.get("comments") or []
        if isinstance(comments, list):
            for c in comments:
                if not isinstance(c, dict):
                    continue
                summary["comments"] += 1
                before = _event_count(rt)
                handle_issue_comment(rt, number, c)
                if _event_count(rt) > before:
                    summary["events"] += 1

    # Known PRs (one per workstream) with state, reviews, check rollup.
    ws_rows = [dict(r) for r in rt.db.list_workstreams_all() if r["pr_number"] is not None]
    for ws in ws_rows:
        ticket = ws["ticket"]
        pr_number = int(ws["pr_number"])
        try:
            view = rt.gh.view_pr(pr_number)
        except Exception:
            continue
        summary["prs"] += 1
        state_key = pr_state_key_from_view(view)
        seen_meta_key = f"pr_seen_state:{ticket}:{pr_number}"
        seen = rt.meta_get(seen_meta_key)
        if seen is None:
            # Baseline observation for a PR opened by runtime; suppress initial OPEN noise.
            rt.meta_set(seen_meta_key, state_key)
            seen = state_key
        if state_key != seen:
            state = str(view.get("state") or "OPEN").upper()
            mc = view.get("mergeCommit")
            merged_sha = ""
            if isinstance(mc, dict):
                merged_sha = str(mc.get("oid") or mc.get("sha") or "")
            elif isinstance(mc, str):
                merged_sha = mc
            created_flag = add_event(
                rt,
                f"pr_state:{ticket}:{pr_number}:{state}:{merged_sha}",
                ticket,
                "github",
                "pr_state",
                {"pr": pr_number, "state": state, "merged_sha": merged_sha, "merged": bool(view.get("merged"))},
            )[1]
            if created_flag:
                summary["events"] += 1
            rt.meta_set(seen_meta_key, state_key)
            if view.get("merged") is True or state == "MERGED":
                if ws["state"] != "merged":
                    with rt.db.tx() as conn:
                        conn.execute(
                            "UPDATE workstreams SET state='merged', updated_at=? WHERE ticket=? AND id=?",
                            (now, ticket, ws["id"]),
                        )
                    if merged_sha:
                        rt.meta_set(f"merge_sha:{ticket}:{ws['id']}", merged_sha)
                    rt.log(ticket, "external_merge", f"PR #{pr_number} merged externally", {"workstream": ws["id"], "pr": pr_number, "merged_sha": merged_sha})
            elif state == "CLOSED":
                if ws["state"] != "closed":
                    with rt.db.tx() as conn:
                        conn.execute(
                            "UPDATE workstreams SET state='closed', updated_at=? WHERE ticket=? AND id=?",
                            (now, ticket, ws["id"]),
                        )
                    rt.log(ticket, "external_close", f"PR #{pr_number} closed without merge", {"workstream": ws["id"], "pr": pr_number})
        # Reviews
        try:
            reviews = rt.gh.list_reviews(pr_number)
        except Exception:
            reviews = []
        runtime_review_ids = _runtime_review_ids(rt)
        for rev in reviews:
            if not isinstance(rev, dict):
                continue
            summary["reviews"] += 1
            rid = rev.get("id")
            rbody = rev.get("body") or ""
            if (rid is not None and str(rid) in runtime_review_ids) or (isinstance(rbody, str) and "<!-- switchyard:" in rbody):
                continue
            if rid is None:
                continue
            author = rev.get("user") or rev.get("author") or {}
            login = author.get("login") if isinstance(author, dict) else None
            created_flag = add_event(
                rt,
                f"pr_review:{ticket}:{pr_number}:{rid}",
                ticket,
                "github",
                "pr_review",
                {
                    "pr": pr_number,
                    "review_id": rid,
                    "state": rev.get("state"),
                    "body": str(rbody)[:4000],
                    "author": login,
                    "commit_id": rev.get("commit_id") or rev.get("commitId"),
                },
            )[1]
            if created_flag:
                summary["events"] += 1
        # Checks
        checks = view.get("statusCheckRollup") or []
        if isinstance(checks, list):
            head_sha = str(view.get("headRefOid") or "")
            for chk in checks:
                if not isinstance(chk, dict):
                    continue
                summary["checks"] += 1
                name = str(chk.get("name") or chk.get("context") or chk.get("checkName") or "check")
                status = str(chk.get("status") or chk.get("state") or "UNKNOWN")
                conclusion = str(chk.get("conclusion") or chk.get("state") or "")
                sha = str(chk.get("headSha") or chk.get("commit") or head_sha)
                created_flag = add_event(
                    rt,
                    f"pr_check:{ticket}:{pr_number}:{sha}:{name}:{status}:{conclusion}",
                    ticket,
                    "github",
                    "pr_check",
                    {
                        "pr": pr_number,
                        "sha": sha,
                        "name": name,
                        "status": status,
                        "conclusion": conclusion,
                    },
                )[1]
                if created_flag:
                    summary["events"] += 1
    rt.log(None, "sync", f"sync issues={summary['issues']} prs={summary['prs']} events={summary['events']}", summary)
    return summary


def _event_count(rt: Runtime) -> int:
    with rt.db.read() as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM events").fetchone()
    return int(row["c"])


def _runtime_review_ids(rt: Runtime) -> set[str]:
    with rt.db.read() as conn:
        rows = conn.execute("SELECT remote_id FROM deliveries WHERE kind='review' AND remote_id IS NOT NULL").fetchall()
    return {str(r["remote_id"]) for r in rows}
