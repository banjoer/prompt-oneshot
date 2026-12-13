"""Lab mode: deterministic outside observations, all through the real pipeline."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from homelab_atlas.api.auth import csrf_session, current_session
from homelab_atlas.api.commands import enqueue
from homelab_atlas.api.deps import get_app_db, get_jobs_db
from homelab_atlas.api.schemas import ClockRequest, ListenerRequest
from homelab_atlas.broker.claim import queue_stats
from homelab_atlas.broker.topology import ROUTING_AGENT, ROUTING_SCAN
from homelab_atlas.store import repository as repo

router = APIRouter(prefix="/api/v1/lab", tags=["lab"])

CANNED_SCAN = {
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

CANNED_AGENT = {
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


@router.post("/scan")
def lab_scan(
    jobs: sqlite3.Connection = Depends(get_jobs_db),
    session=Depends(csrf_session),
) -> JSONResponse:
    command_id = enqueue(
        jobs,
        kind="ingest.scan",
        endpoint="POST /api/v1/lab/scan",
        request_body=dict(CANNED_SCAN),
        routing_key=ROUTING_SCAN,
    )
    return JSONResponse({"commandId": command_id}, status_code=202)


@router.post("/agent")
def lab_agent(
    jobs: sqlite3.Connection = Depends(get_jobs_db),
    session=Depends(csrf_session),
) -> JSONResponse:
    payload = dict(CANNED_AGENT)
    payload["deviceId"] = "dev-macbook"
    payload["collectorId"] = "macbook-agent"
    command_id = enqueue(
        jobs,
        kind="ingest.agent",
        endpoint="POST /api/v1/lab/agent",
        request_body=payload,
        routing_key=ROUTING_AGENT,
    )
    return JSONResponse({"commandId": command_id}, status_code=202)


@router.post("/listener")
def lab_listener(
    body: ListenerRequest,
    jobs: sqlite3.Connection = Depends(get_jobs_db),
    session=Depends(csrf_session),
) -> JSONResponse:
    command_id = enqueue(
        jobs,
        kind="lab.listener",
        endpoint="POST /api/v1/lab/listener",
        request_body=body.model_dump(),
    )
    return JSONResponse({"commandId": command_id}, status_code=202)


@router.post("/clock")
def lab_clock(
    body: ClockRequest,
    jobs: sqlite3.Connection = Depends(get_jobs_db),
    session=Depends(csrf_session),
) -> JSONResponse:
    command_id = enqueue(
        jobs,
        kind="lab.clock",
        endpoint="POST /api/v1/lab/clock",
        request_body=body.model_dump(),
    )
    return JSONResponse({"commandId": command_id}, status_code=202)


@router.get("/state")
def lab_state(
    conn: sqlite3.Connection = Depends(get_app_db),
    jobs: sqlite3.Connection = Depends(get_jobs_db),
    session=Depends(current_session),
) -> dict:
    listeners = int(conn.execute("SELECT COUNT(*) FROM listeners").fetchone()[0])
    counts = repo.dashboard_counts(conn)
    counts["listeners"] = listeners
    return {
        "clockOffsetSeconds": repo.demo_offset(conn),
        "counts": counts,
        "seededCounts": {
            "devices": int(conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0]),
            "interfaces": int(conn.execute("SELECT COUNT(*) FROM interfaces").fetchone()[0]),
            "services": int(conn.execute("SELECT COUNT(*) FROM services").fetchone()[0]),
            "forwards": int(conn.execute("SELECT COUNT(*) FROM forwards").fetchone()[0]),
            "listeners": listeners,
            "collectors": int(conn.execute("SELECT COUNT(*) FROM collectors").fetchone()[0]),
        },
        "queues": queue_stats(jobs),
        "lastCommand": repo.last_command(jobs),
    }
