"""Authenticated read endpoints."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Query, Request

from ..broker import topology
from ..broker.command_log import get_command
from ..core.validation import KINDS
from ..settings import Settings
from ..store import db, repository
from ..store.paths import LibraryOffline
from .auth import require_session
from .problems import Problem

router = APIRouter()


def read_conn(request: Request):
    settings: Settings = request.app.state.settings
    conn = db.connect_app_read(settings.app_db)
    try:
        conn.execute("SELECT 1 FROM devices LIMIT 1").fetchone()
    except sqlite3.DatabaseError as exc:
        conn.close()
        raise LibraryOffline(f"app.db is not ready: {exc}") from exc
    try:
        yield conn
    finally:
        conn.close()


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _seats(settings: Settings) -> list[dict]:
    try:
        conn = db.connect_jobs(settings.jobs_db)
    except (sqlite3.DatabaseError, LibraryOffline):
        return []
    try:
        rows = conn.execute(
            "SELECT * FROM seats ORDER BY CASE name WHEN 'api' THEN 0 ELSE 1 END, name"
        ).fetchall()
        return [
            {
                "name": r["name"], "status": r["status"], "pid": r["pid"],
                "restarts": r["restarts"], "startedAt": r["started_at"],
                "updatedAt": r["updated_at"], "detail": r["detail"],
            }
            for r in rows
        ]
    finally:
        conn.close()


@router.get("/status")
def status(request: Request, conn: sqlite3.Connection = Depends(read_conn)):
    settings = _settings(request)
    values = repository.get_settings(conn)
    try:
        offset = int(values.get("demo_clock_offset_s", "0"))
    except ValueError:
        offset = 0
    queues: dict = {}
    try:
        jconn = db.connect_jobs(settings.jobs_db)
        try:
            queues = topology.queue_depths(jconn)
        finally:
            jconn.close()
    except (sqlite3.DatabaseError, LibraryOffline):
        queues = {}
    return {
        "online": True,
        "appVersion": request.app.state.version,
        "libraryRoot": str(settings.library_root),
        "retrySeconds": 15,
        "demoClockOffsetSeconds": offset,
        "seats": _seats(settings),
        "queues": queues,
        "counts": repository.status_counts(conn),
    }


@router.get("/devices")
def devices(
    request: Request,
    q: str | None = None,
    state: str | None = None,
    segment: str | None = None,
    kind: str | None = None,
    sort: str = "last_seen",
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(read_conn),
):
    if state and state not in ("online", "offline", "unknown"):
        raise Problem(422, "field_invalid", "state must be online, offline or unknown")
    if segment and segment not in ("home", "vps", "other"):
        raise Problem(422, "field_invalid", "segment must be home, vps or other")
    if kind and kind not in KINDS:
        raise Problem(422, "field_invalid", "unknown device kind")
    return repository.list_devices(
        conn, q=q, state=state, segment=segment, kind=kind, sort=sort,
        limit=limit, cursor=cursor,
    )


@router.get("/devices/{device_id}")
def device(device_id: str, conn: sqlite3.Connection = Depends(read_conn)):
    return repository.get_device(conn, device_id)


@router.get("/forwards")
def forwards(
    deviceId: str | None = None,
    conn: sqlite3.Connection = Depends(read_conn),
):
    return repository.list_forwards(conn, deviceId)


@router.get("/forwards/{forward_id}")
def forward(forward_id: str, conn: sqlite3.Connection = Depends(read_conn)):
    return repository.get_forward(conn, forward_id)


@router.get("/collectors")
def collectors(conn: sqlite3.Connection = Depends(read_conn)):
    return repository.list_collectors(conn)


@router.get("/audit")
def audit(
    entity: str | None = None,
    action: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(read_conn),
):
    return repository.list_audit(
        conn, entity=entity, action=action, limit=limit, cursor=cursor,
    )


@router.get("/commands/{command_id}")
def command(command_id: str, request: Request):
    settings = _settings(request)
    conn = db.connect_jobs(settings.jobs_db, readonly=True)
    try:
        result = get_command(conn, command_id)
    finally:
        conn.close()
    if result is None:
        raise Problem(404, "not_found", "command not found")
    return result
