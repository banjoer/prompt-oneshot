"""Event synthesis, consumption and wakeup firing."""
from __future__ import annotations

import json
from typing import Any

from .context import Runtime


def add_event(
    rt: Runtime,
    dedupe_key: str,
    ticket: int | None,
    source: str,
    kind: str,
    payload: dict[str, Any] | None = None,
) -> tuple[int, bool]:
    now = rt.now()
    with rt.db.tx() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO events(dedupe_key, ticket, source, kind, payload_json, state, created_at) "
            "VALUES (?,?,?,?,?, 'pending', ?)",
            (dedupe_key, ticket, source, kind, json.dumps(payload or {}, sort_keys=True), now),
        )
        created = cur.rowcount > 0
        row = conn.execute("SELECT id FROM events WHERE dedupe_key=?", (dedupe_key,)).fetchone()
        event_id = int(row["id"])
    return event_id, created


def consume_events(rt: Runtime, event_ids: list[int]) -> None:
    if not event_ids:
        return
    now = rt.now()
    with rt.db.tx() as conn:
        for eid in event_ids:
            conn.execute(
                "UPDATE events SET state='consumed', processed_at=? WHERE id=? AND state='pending'",
                (now, eid),
            )


def pending_events(rt: Runtime, ticket: int) -> list[dict[str, Any]]:
    rows = rt.db.list_events(ticket=ticket, state="pending")
    out = []
    for r in rows:
        try:
            payload = json.loads(r["payload_json"])
        except ValueError:
            payload = {}
        out.append(
            {
                "id": r["id"],
                "dedupe_key": r["dedupe_key"],
                "ticket": r["ticket"],
                "source": r["source"],
                "kind": r["kind"],
                "payload": payload,
                "created_at": r["created_at"],
            }
        )
    return out


def add_worker_event(
    rt: Runtime,
    run_id: str,
    ticket: int,
    role: str,
    workstream_id: str | None,
    outcome: str,
    reason: str | None = None,
    extra: dict[str, Any] | None = None,
) -> tuple[int, bool]:
    payload: dict[str, Any] = {
        "run": run_id,
        "run_id": run_id,
        "role": role,
        "workstream_id": workstream_id,
        "outcome": outcome,
    }
    if reason:
        payload["reason"] = reason
    if outcome == "rejected":
        payload["event_type"] = "worker_result_rejected"
    if extra:
        payload.update(extra)
    kind = "worker_result_rejected" if outcome == "rejected" else "worker_result"
    return add_event(rt, f"worker:{run_id}", ticket, "internal", kind, payload)


def add_plan_rejected(rt: Runtime, plan_id: str, ticket: int, reason: str) -> tuple[int, bool]:
    return add_event(
        rt,
        f"plan_rejected:{plan_id}",
        ticket,
        "internal",
        "plan_rejected",
        {"plan_id": plan_id, "reason": reason},
    )


def add_plan_interrupted(rt: Runtime, plan_id: str, ticket: int | None, reason: str = "interrupted") -> tuple[int, bool]:
    return add_event(
        rt,
        f"plan_interrupted:{plan_id}",
        ticket,
        "internal",
        "plan_interrupted",
        {"plan_id": plan_id, "reason": reason},
    )


def fire_due_wakeups(rt: Runtime) -> list[int]:
    now = rt.now()
    fired_events: list[int] = []
    with rt.db.tx() as conn:
        rows = list(
            conn.execute(
                "SELECT * FROM wakeups WHERE state='pending' AND due_at <= ? ORDER BY id",
                (now,),
            ).fetchall()
        )
        for row in rows:
            cur = conn.execute(
                "UPDATE wakeups SET state='fired' WHERE id=? AND state='pending'", (row["id"],)
            )
            if cur.rowcount <= 0:
                continue
            wid = row["id"]
            # dedupe key is stable and unique even if firing races
            cur2 = conn.execute(
                "INSERT OR IGNORE INTO events(dedupe_key, ticket, source, kind, payload_json, state, created_at) "
                "VALUES (?,?,?,?,?, 'pending', ?)",
                (
                    f"wake:{wid}",
                    row["ticket"],
                    "wake",
                    "wake",
                    json.dumps(
                        {
                            "wakeup_id": wid,
                            "plan_id": row["plan_id"],
                            "action_index": row["action_index"],
                            "reason": row["reason"],
                            "due_at": row["due_at"],
                        },
                        sort_keys=True,
                    ),
                    now,
                ),
            )
            erow = conn.execute("SELECT id FROM events WHERE dedupe_key=?", (f"wake:{wid}",)).fetchone()
            if erow is not None and cur2.rowcount > 0:
                fired_events.append(int(erow["id"]))
    for eid in fired_events:
        rt.log(None, "wakeup_fired", f"wakeup event {eid} fired")
    return fired_events
