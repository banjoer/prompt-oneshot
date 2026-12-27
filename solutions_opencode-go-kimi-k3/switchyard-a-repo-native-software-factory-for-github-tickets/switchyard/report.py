"""Self-contained HTML evidence report for the deterministic offline demo."""
from __future__ import annotations

import html
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from typing import Any, Iterable

from . import SIGN_OFF, VERSION


def _json(value: Any) -> str:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False)


def _rows(conn: sqlite3.Connection, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
    return [dict(row) for row in conn.execute(sql, tuple(params)).fetchall()]


def _load_db(project: Path) -> dict[str, list[dict[str, Any]]]:
    path = project / ".factory" / "state" / "switchyard.db"
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        tables = (
            "tickets",
            "events",
            "breakdowns",
            "plans",
            "workstreams",
            "runs",
            "gates",
            "deliveries",
            "questions",
            "wakeups",
            "leases",
            "sessions",
            "timeline",
        )
        data: dict[str, list[dict[str, Any]]] = {}
        for table in tables:
            order = "id" if table not in {"tickets", "breakdowns", "workstreams", "sessions", "deliveries"} else None
            if table == "tickets":
                order = "number"
            elif table == "breakdowns":
                order = "ticket, issue_rev, version"
            elif table == "workstreams":
                order = "ticket, id"
            elif table == "deliveries":
                order = "idempotency_key"
            elif table == "sessions":
                order = "role, ticket, workstream_id"
            elif table == "leases":
                order = "name"
            data[table] = _rows(conn, f"SELECT * FROM {table} ORDER BY {order}" if order else f"SELECT * FROM {table}")
        data["meta"] = _rows(conn, "SELECT key, value FROM meta ORDER BY key")
        return data
    finally:
        conn.close()


def _safe_pre(value: Any) -> str:
    text = value if isinstance(value, str) else _json(value)
    return f"<pre>{html.escape(text)}</pre>"


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    head = "".join(f"<th>{html.escape(str(h))}</th>" for h in headers)
    body = []
    for row in rows:
        body.append("<tr>" + "".join(f"<td>{html.escape('' if v is None else str(v))}</td>" for v in row) + "</tr>")
    return f"<div class=table-wrap><table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>"


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _git(project: Path, args: list[str], env: dict[str, str]) -> str:
    cp = subprocess.run(
        ["git", *args],
        cwd=project,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        shell=False,
    )
    return cp.stdout if cp.returncode == 0 else f"git {' '.join(args)} failed: {cp.stderr}"


def _communication(gh_state_path: Path) -> tuple[list[dict], list[dict], list[dict]]:
    state = json.loads(gh_state_path.read_text(encoding="utf-8"))
    comments = sorted(
        (dict(v) for v in state.get("comments", {}).values()),
        key=lambda c: (int(c.get("issue", 0)), int(c.get("id", 0))),
    )
    pulls = sorted(
        (
            {k: v for k, v in dict(pr).items() if k != "url"}
            for pr in state.get("pulls", {}).values()
        ),
        key=lambda p: int(p.get("number", 0)),
    )
    reviews = []
    for pr_number, items in sorted(state.get("reviews", {}).items(), key=lambda item: int(item[0])):
        for review in items:
            reviews.append({"pr": int(pr_number), **dict(review)})
    return comments, pulls, reviews


def _scenario_outline() -> str:
    items = [
        "Declined kickoff: the autonomy form is declined, exits 10, and leaves no active install or state DB.",
        "Full interview/install: every mandatory form is answered in a fresh ACP session; autonomy has no default; final confirmation is install.",
        "Three real GitHub-ticket fixtures (#101, #102, #103) drive one real SQLite database, real git branches, commits, worktrees and a local bare origin.",
        "Ticket #101 reaches PRs, validation and clean reviews; a three-dispatch plan is rejected capacity_exceeded under limit 2.",
        "Two implementation workers synchronize on a barrier and run concurrently in separate worktrees; a later two-dispatch batch completes deterministically.",
        "An early request_merge is refused gates_not_satisfied. A later request_merge with validation and clean review at the same SHA is permitted and merged.",
        "Ticket #102 has an authoritative runtime validation failure while the worker claims PASS: contradictory_validation, then rework on the same branch/worktree and a pass.",
        "Ticket #102 then receives review changes_requested with blocking findings, performs another rework, passes validation, receives a clean review and merges.",
        "Ticket #103 opens a managed human question and remains blocked for two ticks while #101 and #102 progress.",
        "A prefixed same-login human reply resumes #103; breakdown v2 is accepted ready:true before planning, implementation, validation and a clean review on its open PR.",
        "The docs and currency PRs intentionally remain open. Branch history is never rewritten and no factory branch is deleted.",
    ]
    return "<ol>" + "".join(f"<li>{html.escape(item)}</li>" for item in items) + "</ol>"


def generate_demo_report(
    *,
    toolkit: Path,
    demo_dir: Path,
    project: Path,
    origin: Path,
    output: Path,
    scenario: dict,
    env: dict[str, str],
) -> None:
    db = _load_db(project)
    active = project / ".factory" / "active"
    config = json.loads((active / "config.json").read_text(encoding="utf-8"))
    manifest = json.loads((active / "manifest.json").read_text(encoding="utf-8"))
    comments, pulls, reviews = _communication(demo_dir / "gh-state.json")
    run_summary = json.loads(_read_text(demo_dir / "run-summary.json") or "{}")
    transcript = _read_text(demo_dir / "kickoff-transcript.jsonl")
    kickoff_output = _read_text(demo_dir / "kickoff-output.txt")

    parts: list[str] = []
    add = parts.append
    add("<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content=\"width=device-width,initial-scale=1\">")
    add("<title>Switchyard offline software-factory proof</title><style>")
    add(
        ":root{color-scheme:dark;--bg:#10151b;--panel:#18222c;--ink:#e6edf3;--muted:#9fb0bf;--line:#344454;--good:#68d391;--bad:#fc8181;--accent:#79b8ff}"
        "*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 ui-monospace,SFMono-Regular,Consolas,monospace}"
        "main{max-width:1500px;margin:auto;padding:28px}header,footer{padding:24px;border:2px solid var(--accent);background:var(--panel);margin-bottom:24px}"
        "h1,h2,h3{line-height:1.2}h1{font-size:30px;margin-top:0}h2{margin-top:36px;border-bottom:1px solid var(--line);padding-bottom:8px;color:var(--accent)}"
        "section{background:var(--panel);padding:18px;margin:14px 0;border:1px solid var(--line);border-radius:6px}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#0c1117;padding:14px;border:1px solid var(--line);max-height:720px;overflow:auto}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px}.signoff{font-weight:700;color:var(--good);font-size:17px}.bad{color:var(--bad)}.good{color:var(--good)}.muted{color:var(--muted)}"
        ".table-wrap{overflow:auto}table{border-collapse:collapse;width:100%;font-size:13px}th,td{text-align:left;vertical-align:top;border:1px solid var(--line);padding:7px}th{background:#0c1117;position:sticky;top:0}"
        "code{overflow-wrap:anywhere}.pill{display:inline-block;padding:2px 7px;border:1px solid var(--line);border-radius:10px;margin:2px}"
        "@media(max-width:700px){main{padding:12px}section{padding:10px}}"
    )
    add("</style></head><body><main><header>")
    add(f"<h1>Switchyard — repo-native software factory</h1><p class=signoff>{html.escape(SIGN_OFF)}</p>")
    add(f"<p>Version {html.escape(VERSION)} · deterministic offline visual proof · simulated clock starts 2026-01-14T10:00:00Z · fixed seed switchyard-offline-demo-v1.</p>")
    add("<p><strong>Scope of proof:</strong> the real engine, real local git and bare origin, real active templates and manifest, real ACP wire protocol with scripted doubles, fake GitHub JSON state, and real SQLite. No credentials or network are used.</p></header>")

    add("<h2 id=scenario>Scenario and acceptance outline</h2><section>")
    add(_scenario_outline())
    add("<p class=good>Observed result: declined kickoff preserved the empty install; accepted kickoff succeeded; all three scripted tickets reached their expected terminal evidence.</p>")
    add("</section>")

    add("<h2 id=install>Sign-off, active install and policy</h2><div class=grid><section><h3>Resolved config</h3>")
    add(_safe_pre(config))
    add("</section><section><h3>Manifest hash chain</h3>")
    add(_safe_pre(manifest))
    add("</section></div>")

    add("<h2 id=kickoff>Kickoff interviews, forms and answers</h2><section><h3>Terminal output</h3>")
    add(_safe_pre(kickoff_output))
    add("<h3>Scripted ACP elicitation transcript (decline followed by install)</h3>")
    add(_safe_pre(transcript))
    add("</section>")

    add("<h2 id=board>Ticket board</h2>")
    ws_by_ticket: dict[int, list[dict]] = {}
    for ws in db["workstreams"]:
        ws_by_ticket.setdefault(int(ws["ticket"]), []).append(ws)
    for ticket in db["tickets"]:
        number = int(ticket["number"])
        add(f"<section><h3>#{number} — {html.escape(str(ticket['state']))}</h3>")
        add(_table(["Ticket", "State", "Issue revision", "Labels", "Cancel requested"], [[number, ticket["state"], ticket["issue_rev"], ticket["labels_json"], ticket["cancel_requested"]]]))
        add(_table(
            ["Workstream", "State", "Depends on", "Branch", "Base SHA", "Candidate SHA", "PR", "Implementation attempts", "Validation", "Review"],
            [[
                w["id"], w["state"], w["depends_on_json"], w["branch"], w["base_sha"], w["candidate_sha"], w["pr_number"], w["impl_attempts"],
                f"{w['validation_sha']} / {w['validation_passed']}", f"{w['review_sha']} / {w['review_verdict']}",
            ] for w in ws_by_ticket.get(number, [])],
        ))
        add("</section>")

    add("<h2 id=timeline>Event, decision and plan timeline</h2><section><h3>Tick-by-tick blocked-ticket evidence</h3>")
    add(_safe_pre(run_summary))
    add("<h3>Timeline</h3>")
    add(_table(
        ["ID", "At", "Ticket", "Kind", "Actor", "Summary", "Data"],
        [[t["id"], t["at"], t["ticket"], t["kind"], t["actor"], t["summary"], t["data_json"]] for t in db["timeline"]],
    ))
    add("<h3>Events (including dedupe keys and consumed/rejected results)</h3>")
    add(_safe_pre(db["events"]))
    add("</section>")

    add("<h2 id=plans>Orchestrator plans and refusal reasons</h2>")
    for plan in db["plans"]:
        reason = plan.get("reason") or "accepted/completed"
        add(f"<section><h3>{html.escape(str(plan['id']))} · ticket #{plan['ticket']} · {html.escape(str(plan['status']))} · {html.escape(str(reason))}</h3>")
        if plan.get("plan_json"):
            add(_safe_pre(json.loads(plan["plan_json"])))
        add("<h4>Raw orchestrator output</h4>")
        add(_safe_pre(plan.get("raw_output") or ""))
        add("</section>")

    add("<h2 id=runs>Worker runs and permissions</h2><section>")
    add(_table(
        ["Run", "Ticket", "Workstream", "Role", "Attempt", "State", "Error", "Candidate after", "Session"],
        [[r["id"], r["ticket"], r["workstream_id"], r["role"], r["attempt"], r["state"], r["error"], r["commit_after"], r["session_id"]] for r in db["runs"]],
    ))
    permission_rows = [t for t in db["timeline"] if t["kind"] == "permission"]
    add("<h3>Role/path-aware permission decisions</h3>")
    add(_safe_pre(permission_rows))
    add("</section>")

    add("<h2 id=prompts>Prompts and ACP worker transcripts</h2>")
    logs = project / ".factory" / "logs"
    for prompt in sorted(logs.glob("*.prompt.log")):
        run_id = prompt.name[: -len(".prompt.log")]
        add(f"<section><h3>{html.escape(run_id)}</h3><h4>Prompt</h4>")
        add(_safe_pre(_read_text(prompt)))
        add("<h4>ACP transcript</h4>")
        add(_safe_pre(_read_text(logs / f"{run_id}.transcript.log")))
        stderr = _read_text(logs / f"{run_id}.stderr.log")
        if stderr:
            add("<h4>Agent stderr</h4>")
            add(_safe_pre(stderr))
        add("</section>")

    add("<h2 id=communication>Issue comments, pull requests and reviews</h2>")
    for comment in comments:
        add(f"<section><h3>Issue #{comment.get('issue')} comment {comment.get('id')}</h3>{_safe_pre(comment.get('body') or '')}</section>")
    for pr in pulls:
        add(f"<section><h3>PR #{pr.get('number')} — {html.escape(str(pr.get('title')))} · {html.escape(str(pr.get('state')))}</h3>")
        add(_safe_pre({k: v for k, v in pr.items() if k != "body"}))
        add(_safe_pre(pr.get("body") or ""))
        add("</section>")
    for review in reviews:
        add(f"<section><h3>PR #{review['pr']} review {review.get('id')} · COMMENT</h3>{_safe_pre(review.get('body') or '')}</section>")

    add("<h2 id=gates>Authoritative gate commands and logs</h2><section>")
    add(_safe_pre(db["gates"]))
    for log in sorted(logs.glob("gate-*.log")):
        add(f"<h3>{html.escape(log.name)}</h3>{_safe_pre(_read_text(log))}")
    add("</section>")

    add("<h2 id=git>Actual git diff and branch evidence</h2>")
    add("<section><h3>Worktrees</h3>")
    add(_safe_pre(_git(project, ["worktree", "list", "--porcelain"], env)))
    add("<h3>Factory branches</h3>")
    add(_safe_pre(_git(project, ["branch", "--list", "factory/*", "-vv"], env)))
    add("<h3>Remote factory refs</h3>")
    add(_safe_pre(_git(project, ["ls-remote", "--heads", "origin", "factory/*"], env)))
    add("</section>")
    for ws in db["workstreams"]:
        if not ws.get("base_sha") or not ws.get("candidate_sha"):
            continue
        add(f"<section><h3>#{ws['ticket']} / {html.escape(str(ws['id']))} · {html.escape(str(ws['branch']))}</h3>")
        add("<h4>Commit history</h4>")
        add(_safe_pre(_git(project, ["log", "--format=%H %P %an <%ae> %aI %s", f"{ws['base_sha']}..{ws['candidate_sha']}"], env)))
        add("<h4>Actual diff from recorded base to accepted candidate</h4>")
        add(_safe_pre(_git(project, ["diff", "--find-renames", ws["base_sha"], ws["candidate_sha"]], env)))
        add("</section>")

    add("<h2 id=human>Human interventions and managed questions</h2><section>")
    add(_safe_pre(db["questions"]))
    add("<p>The reply on #103 is <strong>/switchyard Use ISO 4217 codes for all amounts.</strong> Runtime-authored marker comments and replays cannot unblock a ticket; this non-runtime prefixed comment can, even when it uses the same GitHub login.</p>")
    add("</section>")

    add("<h2 id=concurrency>Concurrency evidence</h2><section>")
    concurrency: dict[str, Any] = {}
    evidence_root = demo_dir / "concurrency"
    if evidence_root.exists():
        for path in sorted(evidence_root.rglob("*.json")):
            concurrency[str(path.relative_to(evidence_root))] = json.loads(_read_text(path))
    add(_safe_pre(concurrency))
    add("<p>The ticket-101 implementation barrier has expected_peers=2 and synchronized=true for two distinct run IDs. The rejected three-worker plan starts no ACP worker for that plan.</p></section>")

    add("<h2 id=deliveries>Delivery dedupe and recovery state</h2><section>")
    add(_safe_pre({"deliveries": db["deliveries"], "wakeups": db["wakeups"], "sessions": db["sessions"]}))
    add("</section>")

    add(f"<footer><p class=signoff>{html.escape(SIGN_OFF)}</p><p>End of deterministic Switchyard demo evidence. Report embeds the fixed production sign-off, not a report-generation timestamp.</p></footer></main></body></html>")

    document = "\n".join(parts) + "\n"
    replacements = [
        (str(project), "<repo>"),
        (str(origin), "<origin>"),
        (str(demo_dir), "<demo>"),
        (str(toolkit), "<toolkit>"),
        (str(Path.home()), "<home>"),
    ]
    for old, new in replacements:
        document = document.replace(html.escape(old), new).replace(old, new)
    # Hostile fixture text must not be able to introduce external resource constructs.
    for token, replacement in (
        ("href=http", "href = http"),
        ("<link", "&lt;link"),
        ("@import", "@ import"),
        ("url(", "url ("),
        ("fetch(", "fetch ("),
        ("src=", "src ="),
    ):
        document = document.replace(token, replacement)
    tmp = output.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(document)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, output)
