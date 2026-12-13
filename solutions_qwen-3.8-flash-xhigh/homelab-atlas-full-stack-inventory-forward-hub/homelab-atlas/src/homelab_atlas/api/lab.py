"""Lab mode endpoints: canned observations, never a bypass of core logic."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from homelab_atlas.api.commands import _enqueue_ingest, enqueue
from homelab_atlas.api.deps import csrf_session, jobs_db, read_app, session
from homelab_atlas.api.schemas import ClockRequest, ListenerRequest
from homelab_atlas.broker.claim import queue_depths
from homelab_atlas.store import repository

router = APIRouter()

CANNED_SCAN = {
    "collectorId": "home",
    "subnet": "192.168.1.0/24",
    "hosts": [
        {"ip": "192.168.1.10", "mac": "3c:7c:3f:8a:11:02", "vendor": "ASUSTek", "sources": ["arp", "icmp"]},
        {"ip": "192.168.1.78", "mac": "aa:bb:cc:dd:ee:ff", "vendor": "Acme Displays", "sources": ["arp"]},
        {
            "ip": "192.168.1.65",
            "mac": "84:cc:a8:3f:10:25",
            "vendor": "Shelly",
            "sources": ["arp", "shelly"],
            "shelly": {"gen": 2, "model": "SNSW-001X16EU", "fw": "1.2.0"},
        },
    ],
}

CANNED_AGENT = {
    "hostname": "macbook-pro",
    "os": "macOS 15.2",
    "uptimeSeconds": 98234,
    "interfaces": [
        {"name": "en0", "ip": "192.168.1.31", "mac": "6e:2a:7d:44:10:9c", "networkType": "wifi", "segment": "home"},
        {"name": "utun3", "ip": "127.0.0.1", "mac": None, "networkType": "ssh", "segment": "vps"},
    ],
    "services": [
        {"name": "agent", "localHost": "127.0.0.1", "localPort": 9200, "protocol": "http", "healthPath": "/inventory"}
    ],
}


@router.post("/lab/scan")
def lab_scan(request: Request, sess=Depends(csrf_session)):
    return _enqueue_ingest(
        request,
        endpoint="POST /api/v1/lab/scan",
        body=CANNED_SCAN,
        credential={"credentialId": "cred-home", "deviceId": "dev-kamino", "identifier": "home"},
        routing_key="ingest.scan",
        kind="lab.scan",
        idem_key=request.headers.get("Idempotency-Key"),
    )


@router.post("/lab/agent")
def lab_agent(request: Request, sess=Depends(csrf_session)):
    return _enqueue_ingest(
        request,
        endpoint="POST /api/v1/lab/agent",
        body=CANNED_AGENT,
        credential={"credentialId": "cred-agent", "deviceId": "dev-macbook", "identifier": "dev-macbook"},
        routing_key="ingest.agent",
        kind="lab.agent",
        idem_key=request.headers.get("Idempotency-Key"),
    )


@router.post("/lab/listener")
def lab_listener(body: ListenerRequest, request: Request, sess=Depends(csrf_session)):
    if body.action not in ("attach", "detach"):
        from homelab_atlas.api.problems import Problem

        raise Problem("field_invalid", "action must be attach or detach")
    return enqueue(
        request,
        sess,
        kind="lab.listener",
        endpoint="POST /api/v1/lab/listener",
        payload=body.model_dump(),
        idem_key=request.headers.get("Idempotency-Key"),
    )


@router.post("/lab/clock")
def lab_clock(body: ClockRequest, request: Request, sess=Depends(csrf_session)):
    return enqueue(
        request,
        sess,
        kind="lab.clock",
        endpoint="POST /api/v1/lab/clock",
        payload=body.model_dump(),
        idem_key=request.headers.get("Idempotency-Key"),
    )


@router.get("/lab/state")
def lab_state(request: Request, sess=Depends(session)):
    with read_app(request) as conn:
        counts = repository.status_counts(conn)
        counts["collectors"] = conn.execute("SELECT COUNT(*) AS n FROM collectors").fetchone()["n"]
        counts["events"] = conn.execute("SELECT COUNT(*) AS n FROM events").fetchone()["n"]
        offset = int(repository.get_setting(conn, "demo_clock_offset_s", "0") or 0)
    with jobs_db(request) as jobs:
        queues = queue_depths(jobs)
        last_row = jobs.execute(
            "SELECT * FROM commands ORDER BY created_at DESC, rowid DESC LIMIT 1"
        ).fetchone()
        last = repository.command_view(last_row) if last_row is not None else None
    return {
        "clockOffsetSeconds": offset,
        "counts": counts,
        "queues": queues,
        "lastCommand": last,
    }
