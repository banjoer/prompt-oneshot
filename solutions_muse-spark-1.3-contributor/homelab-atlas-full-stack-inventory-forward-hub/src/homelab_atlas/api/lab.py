"""Lab mode — deterministic demonstrations through the real pipelines."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from ..broker import command_log
from ..broker.claim import queue_counts
from ..broker.topology import COMMAND_EXCHANGE, INGEST_EXCHANGE
from ..core.time import iso_now
from ..settings import Settings
from ..store.db import connect_readonly
from ..store.repository import clock_offset
from . import reads
from .auth import Session, require_csrf, require_session
from .commands import enqueue, lookup_idempotent, remember_idempotent
from .problems import Problem
from .schemas import ClockInput, ListenerInput

router = APIRouter(prefix="/api/v1/lab", tags=["lab"])

HOME_SCAN = {
    "collectorId": "home",
    "subnet": "192.168.1.0/24",
    "hosts": [
        {
            "ip": "192.168.1.10",
            "mac": "3c:7c:3f:8a:11:02",
            "vendor": "ASUSTek",
            "sources": ["arp", "icmp"],
        },
        {
            "ip": "192.168.1.78",
            "mac": "aa:bb:cc:dd:ee:ff",
            "vendor": "Acme Displays",
            "sources": ["arp"],
        },
        {
            "ip": "192.168.1.65",
            "mac": "84:cc:a8:3f:10:25",
            "vendor": "Shelly",
            "sources": ["arp", "shelly"],
            "shelly": {"gen": 2, "model": "SNSW-001X16EU", "fw": "1.2.0"},
        },
    ],
}

AGENT_HEARTBEAT = {
    "hostname": "macbook-pro",
    "os": "macOS 15.2",
    "uptimeSeconds": 98234,
    "interfaces": [
        {
            "name": "en0",
            "ip": "192.168.1.31",
            "mac": "6e:2a:7d:44:10:9c",
            "networkType": "wifi",
            "segment": "home",
        },
        {
            "name": "utun3",
            "ip": "127.0.0.1",
            "mac": None,
            "networkType": "ssh",
            "segment": "vps",
        },
    ],
    "services": [
        {
            "name": "agent",
            "localHost": "127.0.0.1",
            "localPort": 9200,
            "protocol": "http",
            "healthPath": "/inventory",
        }
    ],
}


@router.post("/scan", status_code=202)
async def lab_scan(
    request: Request, session: Session = Depends(require_csrf)
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    raw = await request.body()
    endpoint = "/lab/scan"
    stored = lookup_idempotent(settings, endpoint, request, raw)
    if stored:
        return stored
    payload = dict(HOME_SCAN)
    payload["_tokenCollectorId"] = "home"
    payload["_tokenDeviceId"] = None
    command_id = enqueue(
        settings,
        kind="ingest.scan",
        endpoint=endpoint,
        payload=payload,
        exchange=INGEST_EXCHANGE,
        routing_key="scan",
    )
    body = {"commandId": command_id}
    remember_idempotent(settings, endpoint, request, raw, 202, body)
    return JSONResponse(body, status_code=202)


@router.post("/agent", status_code=202)
async def lab_agent(
    request: Request, session: Session = Depends(require_csrf)
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    raw = await request.body()
    endpoint = "/lab/agent"
    stored = lookup_idempotent(settings, endpoint, request, raw)
    if stored:
        return stored
    payload = dict(AGENT_HEARTBEAT)
    payload["collectorId"] = "macbook-agent"
    payload["_tokenCollectorId"] = "macbook-agent"
    payload["_tokenDeviceId"] = "dev-macbook"
    command_id = enqueue(
        settings,
        kind="ingest.agent",
        endpoint=endpoint,
        payload=payload,
        exchange=INGEST_EXCHANGE,
        routing_key="agent",
    )
    body = {"commandId": command_id}
    remember_idempotent(settings, endpoint, request, raw, 202, body)
    return JSONResponse(body, status_code=202)


@router.post("/listener", status_code=202)
async def lab_listener(
    body: ListenerInput, request: Request, session: Session = Depends(require_csrf)
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    if body.action not in ("attach", "detach"):
        raise Problem(422, "field_invalid", "action must be attach or detach.")
    if not (1 <= body.port <= 65535):
        raise Problem(422, "field_invalid", "port must be between 1 and 65535.")
    raw = await request.body()
    endpoint = "/lab/listener"
    stored = lookup_idempotent(settings, endpoint, request, raw)
    if stored:
        return stored
    payload = {
        "kind": "lab.listener",
        "action": body.action,
        "bindAddr": body.bindAddr,
        "port": body.port,
        "sshUser": body.sshUser,
        "sessionId": body.sessionId,
        "sourceIp": body.sourceIp,
        "pid": body.pid,
        "actor": session.user,
    }
    command_id = enqueue(
        settings,
        kind="lab.listener",
        endpoint=endpoint,
        payload=payload,
        exchange=COMMAND_EXCHANGE,
        routing_key="apply",
    )
    response_body = {"commandId": command_id}
    remember_idempotent(settings, endpoint, request, raw, 202, response_body)
    return JSONResponse(response_body, status_code=202)


@router.post("/clock", status_code=202)
async def lab_clock(
    body: ClockInput, request: Request, session: Session = Depends(require_csrf)
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    if not body.reset and not body.advanceSeconds:
        raise Problem(422, "field_invalid", "advanceSeconds is required unless reset is true.")
    raw = await request.body()
    endpoint = "/lab/clock"
    stored = lookup_idempotent(settings, endpoint, request, raw)
    if stored:
        return stored
    payload = {
        "kind": "lab.clock",
        "advanceSeconds": body.advanceSeconds,
        "reset": body.reset,
        "actor": session.user,
    }
    command_id = enqueue(
        settings,
        kind="lab.clock",
        endpoint=endpoint,
        payload=payload,
        exchange=COMMAND_EXCHANGE,
        routing_key="apply",
    )
    response_body = {"commandId": command_id}
    remember_idempotent(settings, endpoint, request, raw, 202, response_body)
    return JSONResponse(response_body, status_code=202)


@router.get("/state")
def lab_state(request: Request, session: Session = Depends(require_session)) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    reader = connect_readonly(settings.app_db)
    try:
        offset = clock_offset(reader)
        counts = reads.lab_counts(reader)
        now = iso_now(offset)
        home = reader.execute("SELECT * FROM collectors WHERE id='home'").fetchone()
        home_status = reads.collector_view(home, now)["status"] if home else "offline"
    finally:
        reader.close()
    jobs = None
    try:
        from ..store.db import connect_write

        conn = connect_write(settings.jobs_db)
        try:
            jobs = queue_counts(conn)
            last = command_log.last_command(conn)
        finally:
            conn.close()
    except Exception:
        jobs = []
        last = None
    return {
        "clockOffsetSeconds": offset,
        "counts": counts,
        "queues": jobs,
        "lastCommand": last,
        "homeCollectorStatus": home_status,
    }
