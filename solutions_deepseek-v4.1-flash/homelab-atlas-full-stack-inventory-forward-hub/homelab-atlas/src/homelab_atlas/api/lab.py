"""Deterministic lab adapter: the only source of outside observations."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from ..broker import topology
from ..broker.command_log import recent_commands
from ..core.validation import FieldInvalid, as_int
from ..settings import Settings
from ..store import db, repository
from .auth import require_csrf
from .jobs import enqueue
from .problems import Problem
from .reads import read_conn
from .schemas import ClockBody, ListenerBody

router = APIRouter()

HOME_SCAN = {
    "collectorId": "home",
    "subnet": "192.168.1.0/24",
    "hosts": [
        {"ip": "192.168.1.10", "mac": "3c:7c:3f:8a:11:02", "vendor": "ASUSTek",
         "sources": ["arp", "icmp"]},
        {"ip": "192.168.1.78", "mac": "aa:bb:cc:dd:ee:ff", "vendor": "Acme Displays",
         "sources": ["arp"]},
        {"ip": "192.168.1.65", "mac": "84:cc:a8:3f:10:25", "vendor": "Shelly",
         "sources": ["arp", "shelly"],
         "shelly": {"gen": 2, "model": "SNSW-001X16EU", "fw": "1.2.0"}},
    ],
}

AGENT_HEARTBEAT = {
    "hostname": "macbook-pro",
    "os": "macOS 15.2",
    "uptimeSeconds": 98234,
    "interfaces": [
        {"name": "en0", "ip": "192.168.1.31", "mac": "6e:2a:7d:44:10:9c",
         "networkType": "wifi", "segment": "home"},
        {"name": "utun3", "ip": "127.0.0.1", "mac": None,
         "networkType": "ssh", "segment": "vps"},
    ],
    "services": [
        {"name": "agent", "localHost": "127.0.0.1", "localPort": 9200,
         "protocol": "http", "healthPath": "/inventory"},
    ],
}

AGENT_TOKEN = {
    "identifier": "macbook-agent",
    "deviceId": "dev-macbook",
    "collectorId": "macbook-agent",
}


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _accepted(body: dict) -> JSONResponse:
    return JSONResponse(body, status_code=202)


def _idem(request: Request) -> str | None:
    value = request.headers.get("Idempotency-Key")
    return value.strip() if value and value.strip() else None


@router.get("/lab/state")
def lab_state(request: Request, conn: sqlite3.Connection = Depends(read_conn)):
    settings = _settings(request)
    values = repository.get_settings(conn)
    try:
        offset = int(values.get("demo_clock_offset_s", "0"))
    except ValueError:
        offset = 0
    queues: dict = {}
    last = None
    try:
        jconn = db.connect_jobs(settings.jobs_db)
        try:
            queues = topology.queue_depths(jconn)
            recent = recent_commands(jconn, limit=1)
            last = recent[0] if recent else None
        finally:
            jconn.close()
    except sqlite3.DatabaseError:
        pass
    counts = repository.status_counts(conn)
    return {
        "clockOffsetSeconds": offset,
        "counts": counts,
        "queues": queues,
        "lastCommand": last,
        "seededDevices": counts["devices"],
    }


@router.post("/lab/scan", dependencies=[Depends(require_csrf)])
def lab_scan(request: Request):
    result = enqueue(
        _settings(request), kind="lab.scan", endpoint="POST /api/v1/lab/scan",
        request_body={"collectorId": "home"}, route="scan",
        message=lambda cid: {
            "commandId": cid, "kind": "lab.scan",
            "collectorId": "home", "scan": HOME_SCAN,
        },
        idempotency_key=_idem(request),
    )
    return _accepted(result)


@router.post("/lab/agent", dependencies=[Depends(require_csrf)])
def lab_agent(request: Request):
    result = enqueue(
        _settings(request), kind="lab.agent", endpoint="POST /api/v1/lab/agent",
        request_body={"hostname": AGENT_HEARTBEAT["hostname"]}, route="agent",
        message=lambda cid: {
            "commandId": cid, "kind": "lab.agent",
            "collectorId": AGENT_TOKEN["collectorId"],
            "token": AGENT_TOKEN, "heartbeat": AGENT_HEARTBEAT,
        },
        idempotency_key=_idem(request),
    )
    return _accepted(result)


@router.post("/lab/listener", dependencies=[Depends(require_csrf)])
def lab_listener(body: ListenerBody, request: Request):
    payload = body.payload()
    if payload.get("action") not in ("attach", "detach"):
        raise Problem(422, "field_invalid", "action must be attach or detach")
    if payload.get("bindAddr", "127.0.0.1") != "127.0.0.1":
        raise Problem(422, "field_invalid", "bindAddr must be 127.0.0.1")
    try:
        port = as_int(payload.get("port"), "port", 1, 65535)
    except FieldInvalid as exc:
        raise Problem(422, "field_invalid", str(exc))
    if payload["action"] == "attach" and not payload.get("sshUser"):
        payload["sshUser"] = "pedro"
    data = {**payload, "port": port}
    result = enqueue(
        _settings(request), kind="lab.listener", endpoint="POST /api/v1/lab/listener",
        request_body=payload, data=data, idempotency_key=_idem(request),
    )
    return _accepted(result)


@router.post("/lab/clock", dependencies=[Depends(require_csrf)])
def lab_clock(body: ClockBody, request: Request):
    payload = body.payload()
    if payload.get("reset"):
        data = {"reset": True}
        request_body = {"reset": True}
    else:
        if payload.get("advanceSeconds") is None:
            raise Problem(422, "field_invalid", "advanceSeconds or reset is required")
        try:
            seconds = as_int(payload["advanceSeconds"], "advanceSeconds",
                             -31536000, 31536000)
        except FieldInvalid as exc:
            raise Problem(422, "field_invalid", str(exc))
        data = {"advanceSeconds": seconds}
        request_body = {"advanceSeconds": seconds}
    result = enqueue(
        _settings(request), kind="lab.clock", endpoint="POST /api/v1/lab/clock",
        request_body=request_body, data=data, idempotency_key=_idem(request),
    )
    return _accepted(result)
