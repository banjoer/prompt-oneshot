"""Apply stage — the only writer of app.db during normal operation."""

from __future__ import annotations

from typing import Any

from ..core.identity import apply_plan
from ..core.presence import recompute
from ..core.time import iso_now
from ..log import get
from ..settings import Settings
from ..store.db import connect_write
from ..store.repository import clock_offset, get_setting

log = get("pipeline.apply")


def apply_normalized(settings: Settings, plan: dict[str, Any], claim: Any) -> dict[str, Any]:
    conn = connect_write(settings.app_db)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            offset = clock_offset(conn)
            now = iso_now(offset)
            touched = apply_plan(conn, plan, now)
            threshold_raw = get_setting(conn, "online_threshold_s", "300")
            try:
                threshold = int(threshold_raw or 300)
            except (TypeError, ValueError):
                threshold = 300
            transitions = recompute(conn, now, threshold, device_ids=sorted(set(touched)))
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    log.info(
        "applied %s: hosts=%s transitions=%s",
        plan.get("kind"),
        len(plan.get("hosts", [])),
        len(transitions),
    )
    return {
        "commandTerminal": True,
        "result": {
            "kind": plan.get("kind"),
            "hosts": len(plan.get("hosts", [])),
            "devices": [
                {
                    "deviceId": host.get("deviceId"),
                    "action": host.get("action"),
                    "created": host.get("create") is not None,
                    "needsReview": host.get("needsReview", False),
                }
                for host in plan.get("hosts", [])
            ],
            "transitions": transitions,
        },
    }
