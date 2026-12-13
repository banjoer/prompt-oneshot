"""Agent heartbeat ingest stage (read-only) → normalized apply message."""

from __future__ import annotations

from typing import Any

from ..broker.publish import publish
from ..broker.topology import APPLY_EXCHANGE
from ..core.identity import build_agent_plan
from ..core.time import iso_now
from ..log import get
from ..settings import Settings
from ..store.db import connect_readonly, connect_write
from ..store.repository import clock_offset

log = get("pipeline.agent")


def ingest_agent(settings: Settings, payload: dict[str, Any], claim: Any) -> None:
    reader = connect_readonly(settings.app_db)
    try:
        offset = clock_offset(reader)
        now = iso_now(offset)
        plan = build_agent_plan(
            reader,
            payload,
            now,
            token_id=payload.get("_tokenCollectorId"),
            token_device_id=payload.get("_tokenDeviceId"),
        )
    finally:
        reader.close()
    jobs = connect_write(settings.jobs_db)
    try:
        publish(
            jobs,
            APPLY_EXCHANGE,
            "apply",
            plan,
            headers={"commandId": claim.headers.get("commandId"), "stage": "apply"},
        )
    finally:
        jobs.close()
    log.info("agent normalized: host=%s", plan.get("hostname"))
