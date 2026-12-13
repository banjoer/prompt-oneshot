"""FastAPI application: API first, SPA last, one loopback origin."""

from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from .. import __version__
from ..broker.claim import queue_counts
from ..core.time import iso_now
from ..settings import Settings
from ..store.db import connect_readonly, connect_write
from ..store.repository import clock_offset
from . import problems, reads, spa
from .auth import Auth, require_session
from .commands import router as commands_router
from .lab import router as lab_router
from .auth import router as auth_router

API_ROUTE_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
READER_DEP = Depends(require_session)


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


def _offline(detail: str = "app.db is missing or corrupt. Run `homelab-atlas migrate`.") -> problems.Problem:
    return problems.Problem(503, "library_offline", detail)


def _reader(settings: Settings):
    return connect_readonly(settings.app_db)


def _seats(app: FastAPI) -> list[dict[str, Any]]:
    supervisor = getattr(app.state, "supervisor", None)
    if supervisor is not None:
        try:
            return supervisor.seat_snapshots()
        except Exception:
            pass
    settings: Settings = app.state.settings
    try:
        conn = connect_write(settings.jobs_db)
        try:
            rows = conn.execute(
                "SELECT * FROM runtime_events WHERE id IN "
                "(SELECT MAX(id) FROM runtime_events GROUP BY seat) ORDER BY seat"
            ).fetchall()
        finally:
            conn.close()
    except Exception:
        return []
    result = []
    for row in rows:
        state = "ready" if row["event"] in ("heartbeat", "started") else (
            "restarting" if row["event"] == "crashed" else "stopped"
        )
        result.append(
            {
                "name": row["seat"],
                "state": state,
                "restarts": None,
                "lastError": row["detail"],
                "startedAt": None,
                "lastHeartbeatAt": row["at"],
                "alive": False,
            }
        )
    return result


def _queues(settings: Settings) -> list[dict[str, Any]]:
    try:
        conn = connect_write(settings.jobs_db)
        try:
            return queue_counts(conn)
        finally:
            conn.close()
    except Exception:
        return []


def create_app(settings: Settings, supervisor=None) -> FastAPI:
    app = FastAPI(
        title="Homelab Atlas",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = settings
    app.state.supervisor = supervisor
    app.add_middleware(SecurityHeaders)
    problems.install(app)
    app.state.auth = Auth(settings)

    @app.exception_handler(sqlite3.Error)
    async def _sqlite(_: Request, exc: sqlite3.Error) -> JSONResponse:
        return problems.response(_offline())

    @app.exception_handler(FileNotFoundError)
    async def _missing(_: Request, exc: FileNotFoundError) -> JSONResponse:
        return problems.response(_offline())

    @app.get("/api/v1/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__}

    app.include_router(auth_router)
    app.include_router(commands_router)
    app.include_router(lab_router)

    protected = APIRouter(prefix="/api/v1", dependencies=[READER_DEP])

    @protected.get("/status")
    def status(request: Request) -> dict[str, Any]:
        reader = _reader(settings)
        try:
            offset = clock_offset(reader)
            counts = reads.counts(reader)
        finally:
            reader.close()
        return {
            "online": True,
            "appVersion": __version__,
            "libraryRoot": str(settings.library_root),
            "retrySeconds": 15,
            "demoClockOffsetSeconds": offset,
            "seats": _seats(request.app),
            "queues": _queues(settings),
            "counts": counts,
            "probeMode": "lab",
            "generatedAt": iso_now(offset),
        }

    @protected.get("/devices")
    def list_devices(
        request: Request,
        q: str | None = None,
        state: str | None = None,
        segment: str | None = None,
        kind: str | None = None,
        sort: str = "last_seen",
        limit: int = 50,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        reader = _reader(settings)
        try:
            return reads.list_devices(
                reader,
                q=q,
                state=state,
                segment=segment,
                kind=kind,
                sort=sort,
                limit=limit,
                cursor=cursor,
            )
        finally:
            reader.close()

    @protected.get("/devices/{device_id}")
    def get_device(device_id: str) -> dict[str, Any]:
        reader = _reader(settings)
        try:
            return reads.device_detail(reader, device_id, settings.vps_host, settings.ssh_user)
        finally:
            reader.close()

    @protected.get("/forwards")
    def list_forwards(deviceId: str | None = None) -> dict[str, Any]:
        reader = _reader(settings)
        try:
            return reads.list_forwards(reader, deviceId, settings.vps_host, settings.ssh_user)
        finally:
            reader.close()

    @protected.get("/forwards/{forward_id}")
    def get_forward(forward_id: str) -> dict[str, Any]:
        reader = _reader(settings)
        try:
            return reads.forward_detail(reader, forward_id, settings.vps_host, settings.ssh_user)
        finally:
            reader.close()

    @protected.get("/collectors")
    def list_collectors() -> dict[str, Any]:
        reader = _reader(settings)
        try:
            return reads.list_collectors(reader)
        finally:
            reader.close()

    @protected.get("/audit")
    def list_audit(
        entity: str | None = None,
        action: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        reader = _reader(settings)
        try:
            return reads.list_audit(
                reader, entity=entity, action=action, limit=limit, cursor=cursor
            )
        finally:
            reader.close()

    @protected.get("/audit/actions")
    def audit_actions() -> dict[str, Any]:
        reader = _reader(settings)
        try:
            return {"items": reads.audit_actions(reader)}
        finally:
            reader.close()

    app.include_router(protected)

    @app.api_route("/api/{rest:path}", methods=API_ROUTE_METHODS, include_in_schema=False)
    def api_not_found(rest: str) -> JSONResponse:
        raise problems.Problem(404, "not_found", "No such API route.")

    mounted = spa.mount(app, settings)
    if not mounted:

        @app.get("/{rest:path}", include_in_schema=False)
        def spa_missing(rest: str) -> JSONResponse:
            raise problems.Problem(
                503,
                "library_offline",
                "The SPA build is missing. Run `make web-build`.",
            )

    return app
