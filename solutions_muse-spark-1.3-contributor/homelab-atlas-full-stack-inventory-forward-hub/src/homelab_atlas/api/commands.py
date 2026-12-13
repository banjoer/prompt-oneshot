"""Command-publishing endpoints and durable enqueue helpers."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from ..broker import command_log
from ..broker.publish import publish_in_transaction
from ..broker.topology import COMMAND_EXCHANGE, INGEST_EXCHANGE
from ..core.forwards import DeclarationInvalid, dry_run, normalize_declaration
from ..core.ids import new_ulid
from ..core.time import iso_now
from ..settings import Settings
from ..store.db import connect_readonly, connect_write
from ..store.repository import clock_offset
from .auth import Session, require_csrf, require_session
from .problems import Problem
from .schemas import (
    AgentPayload,
    DevicePatch,
    ForwardDeclaration,
    MergeRequest,
    ScanPayload,
    SplitRequest,
)
from .tokens import TokenMeta, require_device_token

router = APIRouter(prefix="/api/v1", tags=["commands"])


def enqueue(
    settings: Settings,
    *,
    kind: str,
    endpoint: str,
    payload: dict[str, Any],
    exchange: str,
    routing_key: str,
) -> str:
    conn = connect_write(settings.jobs_db)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            command_id = command_log.create_command(conn, kind, endpoint, payload)
            publish_in_transaction(
                conn,
                exchange,
                routing_key,
                payload,
                headers={"commandId": command_id, "kind": kind},
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    return command_id


def lookup_idempotent(
    settings: Settings, endpoint: str, request: Request, raw: bytes
) -> JSONResponse | None:
    key = request.headers.get("Idempotency-Key")
    if not key:
        return None
    conn = connect_write(settings.jobs_db)
    try:
        stored = command_log.replay(conn, endpoint, key, raw)
    except command_log.IdempotencyConflict as exc:
        raise Problem(409, "conflict", str(exc))
    finally:
        conn.close()
    if stored is None:
        return None
    return JSONResponse(stored["body"], status_code=int(stored.get("status", 202)))


def remember_idempotent(
    settings: Settings,
    endpoint: str,
    request: Request,
    raw: bytes,
    status_code: int,
    body: dict[str, Any],
) -> None:
    key = request.headers.get("Idempotency-Key")
    if not key:
        return
    conn = connect_write(settings.jobs_db)
    try:
        command_log.remember(conn, endpoint, key, raw, status_code, body)
    finally:
        conn.close()


def _read_one(settings: Settings, sql: str, params: tuple[Any, ...]) -> Any:
    reader = connect_readonly(settings.app_db)
    try:
        return reader.execute(sql, params).fetchone()
    finally:
        reader.close()


def _demo_now(settings: Settings) -> str:
    reader = connect_readonly(settings.app_db)
    try:
        return iso_now(clock_offset(reader))
    finally:
        reader.close()


def _actor(session: Session) -> str:
    return session.user


@router.patch("/devices/{device_id}", status_code=202)
async def patch_device(
    device_id: str,
    body: DevicePatch,
    request: Request,
    session: Session = Depends(require_csrf),
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    if body.name is None and body.ignored is None:
        raise Problem(422, "field_invalid", "Provide name and/or ignored.")
    if body.name is not None and not body.name.strip():
        raise Problem(422, "field_invalid", "name must not be empty.")
    if _read_one(settings, "SELECT id FROM devices WHERE id=?", (device_id,)) is None:
        raise Problem(404, "not_found", "Device not found.")
    raw = await request.body()
    endpoint = f"/devices/{device_id}"
    stored = lookup_idempotent(settings, endpoint, request, raw)
    if stored:
        return stored
    payload = {
        "kind": "device.patch",
        "deviceId": device_id,
        "name": body.name,
        "ignored": body.ignored,
        "actor": _actor(session),
    }
    command_id = enqueue(
        settings,
        kind="device.patch",
        endpoint=endpoint,
        payload=payload,
        exchange=COMMAND_EXCHANGE,
        routing_key="apply",
    )
    response = {"commandId": command_id}
    remember_idempotent(settings, endpoint, request, raw, 202, response)
    return JSONResponse(response, status_code=202)


@router.post("/devices/{target_id}/merge", status_code=202)
async def merge_devices(
    target_id: str,
    body: MergeRequest,
    request: Request,
    session: Session = Depends(require_csrf),
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    if target_id == body.sourceId:
        raise Problem(422, "field_invalid", "sourceId must differ from targetId.")
    if _read_one(settings, "SELECT id FROM devices WHERE id=?", (target_id,)) is None:
        raise Problem(404, "not_found", "Target device not found.")
    if _read_one(settings, "SELECT id FROM devices WHERE id=?", (body.sourceId,)) is None:
        raise Problem(404, "not_found", "Source device not found.")
    raw = await request.body()
    endpoint = f"/devices/{target_id}/merge"
    stored = lookup_idempotent(settings, endpoint, request, raw)
    if stored:
        return stored
    payload = {
        "kind": "device.merge",
        "targetId": target_id,
        "sourceId": body.sourceId,
        "actor": _actor(session),
    }
    command_id = enqueue(
        settings,
        kind="device.merge",
        endpoint=endpoint,
        payload=payload,
        exchange=COMMAND_EXCHANGE,
        routing_key="apply",
    )
    response = {"commandId": command_id}
    remember_idempotent(settings, endpoint, request, raw, 202, response)
    return JSONResponse(response, status_code=202)


@router.post("/devices/{source_id}/split", status_code=202)
async def split_device(
    source_id: str,
    body: SplitRequest,
    request: Request,
    session: Session = Depends(require_csrf),
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    if not body.name.strip():
        raise Problem(422, "field_invalid", "name must not be empty.")
    if _read_one(settings, "SELECT id FROM devices WHERE id=?", (source_id,)) is None:
        raise Problem(404, "not_found", "Source device not found.")
    if (
        _read_one(
            settings,
            "SELECT id FROM interfaces WHERE id=? AND device_id=?",
            (body.interfaceId, source_id),
        )
        is None
    ):
        raise Problem(422, "field_invalid", "interfaceId must belong to the source device.")
    raw = await request.body()
    endpoint = f"/devices/{source_id}/split"
    stored = lookup_idempotent(settings, endpoint, request, raw)
    if stored:
        return stored
    payload = {
        "kind": "device.split",
        "sourceId": source_id,
        "interfaceId": body.interfaceId,
        "name": body.name.strip(),
        "deviceKind": body.kind,
        "actor": _actor(session),
    }
    command_id = enqueue(
        settings,
        kind="device.split",
        endpoint=endpoint,
        payload=payload,
        exchange=COMMAND_EXCHANGE,
        routing_key="apply",
    )
    response = {"commandId": command_id}
    remember_idempotent(settings, endpoint, request, raw, 202, response)
    return JSONResponse(response, status_code=202)


@router.post("/forwards/dry-run")
async def forward_dry_run(
    body: ForwardDeclaration,
    request: Request,
    session: Session = Depends(require_csrf),
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    reader = connect_readonly(settings.app_db)
    try:
        now = iso_now(clock_offset(reader))
        try:
            result = dry_run(
                reader,
                body.model_dump(),
                now,
                settings.vps_host,
                settings.ssh_user,
            )
        except DeclarationInvalid as exc:
            raise Problem(
                422,
                "field_invalid",
                exc.message,
                extra={"errors": [{"loc": [exc.field], "msg": exc.message}]},
            )
    finally:
        reader.close()
    if not result["ok"]:
        raise Problem(
            409,
            "conflict",
            "A forward already declares this bind address and port.",
            extra=result,
        )
    return JSONResponse(result, status_code=200)


@router.post("/forwards", status_code=202)
async def create_forward(
    body: ForwardDeclaration,
    request: Request,
    session: Session = Depends(require_csrf),
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    try:
        declaration = normalize_declaration(body.model_dump())
    except DeclarationInvalid as exc:
        raise Problem(
            422,
            "field_invalid",
            exc.message,
            extra={"errors": [{"loc": [exc.field], "msg": exc.message}]},
        )
    if not declaration.get("deviceId"):
        raise Problem(422, "field_invalid", "deviceId is required.")
    device = _read_one(
        settings, "SELECT id FROM devices WHERE id=?", (declaration["deviceId"],)
    )
    if device is None:
        raise Problem(422, "field_invalid", "deviceId does not exist.")
    existing = _read_one(
        settings,
        "SELECT id FROM forwards WHERE bind_addr=? AND bind_port=?",
        (declaration["bindAddr"], declaration["bindPort"]),
    )
    if existing:
        raise Problem(
            409,
            "conflict",
            "A forward already declares this bind address and port.",
            extra={
                "collisions": [
                    {
                        "kind": "declared",
                        "bindAddr": declaration["bindAddr"],
                        "port": declaration["bindPort"],
                        "forwardId": existing["id"],
                    }
                ]
            },
        )
    raw = await request.body()
    endpoint = "/forwards"
    stored = lookup_idempotent(settings, endpoint, request, raw)
    if stored:
        return stored
    forward_id = new_ulid()
    payload = {
        "kind": "forward.create",
        "declaration": declaration,
        "forwardId": forward_id,
        "actor": _actor(session),
    }
    command_id = enqueue(
        settings,
        kind="forward.create",
        endpoint=endpoint,
        payload=payload,
        exchange=COMMAND_EXCHANGE,
        routing_key="apply",
    )
    response = {"commandId": command_id}
    remember_idempotent(settings, endpoint, request, raw, 202, response)
    return JSONResponse(response, status_code=202)


def _enqueue_forward_action(
    settings: Settings,
    request: Request,
    forward_id: str,
    kind: str,
    endpoint: str,
    session: Session,
    raw: bytes,
) -> JSONResponse:
    if _read_one(settings, "SELECT id FROM forwards WHERE id=?", (forward_id,)) is None:
        raise Problem(404, "not_found", "Forward not found.")
    stored = lookup_idempotent(settings, endpoint, request, raw)
    if stored:
        return stored
    payload = {
        "kind": kind,
        "forwardId": forward_id,
        "actor": _actor(session),
    }
    routing = "verify" if kind == "forward.verify" else "apply"
    command_id = enqueue(
        settings,
        kind=kind,
        endpoint=endpoint,
        payload=payload,
        exchange=COMMAND_EXCHANGE,
        routing_key=routing,
    )
    response = {"commandId": command_id}
    remember_idempotent(settings, endpoint, request, raw, 202, response)
    return JSONResponse(response, status_code=202)


@router.post("/forwards/{forward_id}/verify", status_code=202)
async def verify_forward(
    forward_id: str, request: Request, session: Session = Depends(require_csrf)
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    raw = await request.body()
    return _enqueue_forward_action(
        settings, request, forward_id, "forward.verify", f"/forwards/{forward_id}/verify", session, raw
    )


@router.post("/forwards/{forward_id}/disable", status_code=202)
async def disable_forward(
    forward_id: str, request: Request, session: Session = Depends(require_csrf)
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    raw = await request.body()
    return _enqueue_forward_action(
        settings, request, forward_id, "forward.disable", f"/forwards/{forward_id}/disable", session, raw
    )


@router.delete("/forwards/{forward_id}", status_code=202)
async def delete_forward(
    forward_id: str, request: Request, session: Session = Depends(require_csrf)
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    raw = await request.body()
    return _enqueue_forward_action(
        settings, request, forward_id, "forward.delete", f"/forwards/{forward_id}", session, raw
    )


@router.get("/commands/{command_id}")
def get_command(command_id: str, request: Request, session: Session = Depends(require_session)) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    conn = connect_write(settings.jobs_db)
    try:
        command = command_log.get_command(conn, command_id)
    finally:
        conn.close()
    if command is None:
        raise Problem(404, "not_found", "Command not found.")
    return command


def _ingest(
    settings: Settings,
    payload: dict[str, Any],
    meta: TokenMeta,
    endpoint: str,
    kind: str,
    routing_key: str,
) -> str:
    body = dict(payload)
    body["_tokenCollectorId"] = meta.collector_id
    body["_tokenDeviceId"] = meta.device_id
    return enqueue(
        settings,
        kind=kind,
        endpoint=endpoint,
        payload=body,
        exchange=INGEST_EXCHANGE,
        routing_key=routing_key,
    )


@router.post("/ingest/scan", status_code=202, dependencies=[])
async def ingest_scan(
    request: Request,
    body: ScanPayload,
    meta: TokenMeta = Depends(require_device_token),
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    if body.collectorId and meta.collector_id and body.collectorId != meta.collector_id:
        raise Problem(403, "forbidden", "The device token is not valid for this collector.")
    raw = await request.body()
    endpoint = "/ingest/scan"
    stored = lookup_idempotent(settings, endpoint, request, raw)
    if stored:
        return stored
    command_id = _ingest(
        settings,
        body.model_dump(),
        meta,
        endpoint,
        "ingest.scan",
        "scan",
    )
    response = {"commandId": command_id}
    remember_idempotent(settings, endpoint, request, raw, 202, response)
    return JSONResponse(response, status_code=202)


@router.post("/ingest/agent", status_code=202, dependencies=[])
async def ingest_agent(
    request: Request,
    body: AgentPayload,
    meta: TokenMeta = Depends(require_device_token),
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    raw = await request.body()
    endpoint = "/ingest/agent"
    stored = lookup_idempotent(settings, endpoint, request, raw)
    if stored:
        return stored
    command_id = _ingest(
        settings,
        body.model_dump(),
        meta,
        endpoint,
        "ingest.agent",
        "agent",
    )
    response = {"commandId": command_id}
    remember_idempotent(settings, endpoint, request, raw, 202, response)
    return JSONResponse(response, status_code=202)
