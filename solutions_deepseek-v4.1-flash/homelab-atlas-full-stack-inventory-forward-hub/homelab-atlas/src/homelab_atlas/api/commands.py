"""Authenticated mutations and machine ingest endpoints."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import JSONResponse

from ..core.forwards import diff_lines, ssh_snippet, termius
from ..core.validation import validate_forward_payload
from ..settings import Settings
from ..store import db, repository
from .auth import require_csrf, require_device_token
from .jobs import enqueue
from .problems import Problem
from .reads import read_conn
from .schemas import (
    ClockBody, DevicePatchBody, ForwardBody, ListenerBody, MergeBody,
    ScanBody, SplitBody,
)

router = APIRouter(dependencies=[Depends(require_csrf)])
ingest_router = APIRouter()


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _idem(request: Request) -> str | None:
    value = request.headers.get("Idempotency-Key")
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if len(value) > 200:
        raise Problem(422, "field_invalid", "Idempotency-Key is too long")
    return value


def _accepted(body: dict) -> JSONResponse:
    return JSONResponse(body, status_code=202)


def _ensure_device(conn: sqlite3.Connection, device_id: str) -> None:
    if not device_id:
        raise Problem(422, "field_invalid", "deviceId is required")
    row = conn.execute("SELECT id FROM devices WHERE id = ?", (device_id,)).fetchone()
    if row is None:
        raise Problem(404, "not_found", "device not found")


def _ensure_forward(conn: sqlite3.Connection, forward_id: str) -> None:
    row = conn.execute("SELECT id FROM forwards WHERE id = ?", (forward_id,)).fetchone()
    if row is None:
        raise Problem(404, "not_found", "forward not found")


def _dry_run(conn: sqlite3.Connection, settings: Settings, payload: dict) -> dict:
    declaration = {
        "deviceId": payload["deviceId"],
        "direction": payload["direction"],
        "bindAddr": payload["bindAddr"],
        "bindPort": payload["bindPort"],
        "targetHost": payload["targetHost"],
        "targetPort": payload["targetPort"],
        "protocol": payload["protocol"],
        "enabled": payload["enabled"],
    }
    listener_row = conn.execute(
        "SELECT l.*, s.source_ip AS source_ip FROM listeners l "
        "LEFT JOIN ssh_sessions s ON s.id = l.session_id "
        "WHERE l.bind_addr = ? AND l.port = ?",
        (payload["bindAddr"], payload["bindPort"]),
    ).fetchone()
    listener = repository.listener_view(listener_row) if listener_row else None
    if listener is not None:
        listener["sourceIp"] = listener_row["source_ip"]
    declared = conn.execute(
        "SELECT id, device_id FROM forwards WHERE bind_addr = ? AND bind_port = ?",
        (payload["bindAddr"], payload["bindPort"]),
    ).fetchone()
    collision = None
    if declared:
        collision = {"kind": "declaration", "id": declared["id"],
                     "deviceId": declared["device_id"],
                     "detail": "another declaration already owns this port"}
    elif listener:
        collision = {"kind": "listener", "port": payload["bindPort"],
                     "detail": "an observed listener already owns this port"}
    values = repository.get_settings(conn)
    vps_host = values.get("vps_host", settings.vps_host)
    ssh_user = values.get("ssh_user", settings.ssh_user)
    body = {
        "ok": collision is None,
        "collision": collision,
        "declaration": declaration,
        "observedListener": listener,
        "diff": diff_lines(declaration, listener, collision),
        "snippet": ssh_snippet(payload["bindPort"], payload["targetHost"],
                               payload["targetPort"], ssh_user, vps_host),
        "termius": termius(payload["bindPort"], payload["targetHost"],
                           payload["targetPort"], vps_host),
    }
    return body


@router.patch("/devices/{device_id}")
def patch_device(
    device_id: str, body: DevicePatchBody, request: Request,
    conn: sqlite3.Connection = Depends(read_conn),
):
    _ensure_device(conn, device_id)
    data: dict = {"deviceId": device_id}
    if body.name is not None:
        if not body.name.strip():
            raise Problem(422, "field_invalid", "name must be a non-empty string")
        data["name"] = body.name.strip()
    if body.ignored is not None:
        data["ignored"] = body.ignored
    if "name" not in data and "ignored" not in data:
        raise Problem(422, "field_invalid", "provide name and/or ignored")
    result = enqueue(
        _settings(request), kind="device.patch",
        endpoint=f"PATCH /api/v1/devices/{device_id}",
        request_body=body.model_dump(by_alias=True, exclude_none=True),
        data=data, idempotency_key=_idem(request),
    )
    return _accepted(result)


@router.post("/devices/{target_id}/merge")
def merge_device(
    target_id: str, body: MergeBody, request: Request,
    conn: sqlite3.Connection = Depends(read_conn),
):
    _ensure_device(conn, target_id)
    _ensure_device(conn, body.source_id)
    if target_id == body.source_id:
        raise Problem(422, "field_invalid", "sourceId and targetId must differ")
    result = enqueue(
        _settings(request), kind="device.merge",
        endpoint=f"POST /api/v1/devices/{target_id}/merge",
        request_body=body.model_dump(by_alias=True),
        data={"targetId": target_id, "sourceId": body.source_id},
        idempotency_key=_idem(request),
    )
    return _accepted(result)


@router.post("/devices/{source_id}/split")
def split_device(
    source_id: str, body: SplitBody, request: Request,
    conn: sqlite3.Connection = Depends(read_conn),
):
    _ensure_device(conn, source_id)
    if not body.name.strip():
        raise Problem(422, "field_invalid", "name must be a non-empty string")
    if body.kind is not None and body.kind not in repository_kinds():
        raise Problem(422, "field_invalid", "kind is not a valid device kind")
    iface = conn.execute(
        "SELECT id FROM interfaces WHERE id = ? AND device_id = ?",
        (body.interface_id, source_id),
    ).fetchone()
    if iface is None:
        raise Problem(404, "not_found", "interface not found on this device")
    result = enqueue(
        _settings(request), kind="device.split",
        endpoint=f"POST /api/v1/devices/{source_id}/split",
        request_body=body.model_dump(by_alias=True),
        data={"deviceId": source_id, "interfaceId": body.interface_id,
              "name": body.name.strip(), "kind": body.kind},
        idempotency_key=_idem(request),
    )
    return _accepted(result)


def repository_kinds() -> set[str]:
    from ..core.validation import KINDS

    return KINDS


@router.post("/forwards/dry-run")
def dry_run(
    body: ForwardBody, request: Request,
    conn: sqlite3.Connection = Depends(read_conn),
):
    payload = validate_forward_payload(body.payload())
    _ensure_device(conn, payload["deviceId"])
    result = _dry_run(conn, _settings(request), payload)
    if result["collision"] is not None:
        raise Problem(
            409, "conflict",
            f"bind {payload['bindAddr']}:{payload['bindPort']} already has a "
            f"{result['collision']['kind']}",
            extra=result,
        )
    return result


@router.post("/forwards")
def create_forward(
    body: ForwardBody, request: Request,
    conn: sqlite3.Connection = Depends(read_conn),
):
    payload = validate_forward_payload(body.payload())
    _ensure_device(conn, payload["deviceId"])
    duplicate = conn.execute(
        "SELECT id FROM forwards WHERE bind_addr = ? AND bind_port = ?",
        (payload["bindAddr"], payload["bindPort"]),
    ).fetchone()
    if duplicate:
        raise Problem(409, "conflict", "bind address and port are already declared")
    listener = conn.execute(
        "SELECT 1 FROM listeners WHERE bind_addr = ? AND port = ?",
        (payload["bindAddr"], payload["bindPort"]),
    ).fetchone()
    if listener:
        raise Problem(409, "conflict", "bind address and port already have an observed listener")
    result = enqueue(
        _settings(request), kind="forward.create",
        endpoint="POST /api/v1/forwards",
        request_body=body.model_dump(by_alias=True),
        data=payload, idempotency_key=_idem(request),
    )
    return _accepted(result)


@router.post("/forwards/{forward_id}/verify")
def verify_forward(
    forward_id: str, request: Request,
    conn: sqlite3.Connection = Depends(read_conn),
):
    _ensure_forward(conn, forward_id)
    result = enqueue(
        _settings(request), kind="forward.verify",
        endpoint=f"POST /api/v1/forwards/{forward_id}/verify",
        request_body={"forwardId": forward_id},
        data={"forwardId": forward_id}, idempotency_key=_idem(request),
    )
    return _accepted(result)


@router.post("/forwards/{forward_id}/disable")
def disable_forward(
    forward_id: str, request: Request,
    conn: sqlite3.Connection = Depends(read_conn),
):
    _ensure_forward(conn, forward_id)
    result = enqueue(
        _settings(request), kind="forward.disable",
        endpoint=f"POST /api/v1/forwards/{forward_id}/disable",
        request_body={"forwardId": forward_id},
        data={"forwardId": forward_id}, idempotency_key=_idem(request),
    )
    return _accepted(result)


@router.delete("/forwards/{forward_id}")
def delete_forward(
    forward_id: str, request: Request,
    conn: sqlite3.Connection = Depends(read_conn),
):
    _ensure_forward(conn, forward_id)
    result = enqueue(
        _settings(request), kind="forward.delete",
        endpoint=f"DELETE /api/v1/forwards/{forward_id}",
        request_body={"forwardId": forward_id},
        data={"forwardId": forward_id}, idempotency_key=_idem(request),
    )
    return _accepted(result)


# ---------------------------------------------------------------------------
# Machine ingest
# ---------------------------------------------------------------------------


@ingest_router.post("/ingest/scan")
def ingest_scan(
    body: ScanBody, request: Request,
    token: dict = Depends(require_device_token),
):
    collector_id = body.collector_id or token["identifier"]
    if collector_id != token["identifier"]:
        raise Problem(403, "forbidden", "collectorId does not match the device token")
    scan = body.payload()
    scan["collectorId"] = collector_id
    result = enqueue(
        _settings(request), kind="ingest.scan",
        endpoint="POST /api/v1/ingest/scan",
        request_body=scan, route="scan",
        message=lambda cid: {
            "commandId": cid, "kind": "ingest.scan",
            "collectorId": collector_id, "scan": scan,
        },
        idempotency_key=_idem(request),
    )
    return _accepted(result)


@ingest_router.post("/ingest/agent")
def ingest_agent(
    request: Request,
    body: dict = Body(...),
    token: dict = Depends(require_device_token),
):
    if not isinstance(body, dict):
        raise Problem(422, "field_invalid", "agent heartbeat must be an object")
    result = enqueue(
        _settings(request), kind="ingest.agent",
        endpoint="POST /api/v1/ingest/agent",
        request_body=body, route="agent",
        message=lambda cid: {
            "commandId": cid, "kind": "ingest.agent",
            "collectorId": token["identifier"],
            "token": token,
            "heartbeat": body,
        },
        idempotency_key=_idem(request),
    )
    return _accepted(result)
