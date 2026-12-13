"""Mutating API endpoints: enqueue commands into the durable broker."""

from __future__ import annotations

import hashlib
import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from homelab_atlas.api.deps import csrf_session, jobs_db, read_app, settings_of, session
from homelab_atlas.api.problems import Problem
from homelab_atlas.api.schemas import (
    DevicePatch,
    ForwardDeclaration,
    MergeRequest,
    SplitRequest,
)
from homelab_atlas.broker import command_log
from homelab_atlas.broker.command_log import IdempotencyConflict
from homelab_atlas.broker.publish import publish
from homelab_atlas.core.forwards import (
    diff_lines,
    snippet,
    termius,
    validate_bind,
    validate_target,
)
from homelab_atlas.core.ids import new_ulid
from homelab_atlas.core.time import iso_now
from homelab_atlas.store import repository

router = APIRouter()

ALLOWED_KINDS = {"phone", "printer", "laptop", "server", "vps", "shelly", "iot", "other", "unknown"}

# routing key per command kind
COMMAND_ROUTES = {
    "device.rename": "command.apply",
    "device.ignore": "command.apply",
    "device.update": "command.apply",
    "device.merge": "command.apply",
    "device.split": "command.apply",
    "forward.create": "command.apply",
    "forward.disable": "command.apply",
    "forward.delete": "command.apply",
    "lab.listener": "command.apply",
    "lab.clock": "command.apply",
}


def payload_hash(payload: dict) -> str:
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _replay(request: Request, jobs, endpoint: str, idem_key: str | None, digest: str):
    if not idem_key:
        return None
    try:
        found, stored = command_log.lookup(jobs, endpoint, idem_key, digest)
    except IdempotencyConflict as exc:
        raise Problem("conflict", str(exc)) from exc
    if found:
        return JSONResponse(stored["body"], status_code=stored["status"])
    return None


def _finish(
    jobs,
    command_id: str,
    *,
    endpoint: str | None,
    idem_key: str | None,
    digest: str,
) -> JSONResponse:
    body = {"commandId": command_id}
    if idem_key and endpoint:
        command_log.store(jobs, endpoint, idem_key, digest, 202, body)
    return JSONResponse(body, status_code=202)


def enqueue(
    request: Request,
    sess,
    *,
    kind: str,
    endpoint: str,
    payload: dict,
    routing_key: str | None = None,
    idem_key: str | None = None,
) -> JSONResponse:
    digest = payload_hash({"kind": kind, "payload": payload})
    with jobs_db(request) as jobs:
        replay = _replay(request, jobs, endpoint, idem_key, digest)
        if replay is not None:
            return replay
        command_id = new_ulid()
        now = iso_now()
        jobs.execute(
            "INSERT INTO commands(id, kind, endpoint, status, request_json, result_json,"
            " problem_json, created_at, updated_at) VALUES(?, ?, ?, 'queued', ?, NULL, NULL, ?, ?)",
            (command_id, kind, endpoint, json.dumps(payload, separators=(",", ":")), now, now),
        )
        route = routing_key or COMMAND_ROUTES.get(kind)
        if route is None:
            raise Problem("internal_error", f"no route for command kind {kind}")
        if kind == "forward.verify":
            message = {"commandId": command_id, "forwardId": payload.get("forwardId"), "actor": sess.user}
        else:
            message = {
                "commandId": command_id,
                "kind": kind,
                "request": payload,
                "actor": sess.user,
            }
        publish(jobs, route, message)
        return _finish(jobs=jobs, command_id=command_id, endpoint=endpoint, idem_key=idem_key, digest=digest)


def _not_found_if_device_missing(request: Request, device_id: str) -> None:
    with read_app(request) as conn:
        if repository.get_device(conn, device_id) is None:
            raise Problem("not_found", f"device {device_id} does not exist")


@router.patch("/devices/{device_id}")
def patch_device(device_id: str, body: DevicePatch, request: Request, sess=Depends(csrf_session)):
    if body.name is None and body.ignored is None:
        raise Problem("field_invalid", "provide name and/or ignored")
    if body.name is not None and not body.name.strip():
        raise Problem("field_invalid", "name must not be empty")
    _not_found_if_device_missing(request, device_id)
    payload_request: dict = {"deviceId": device_id}
    if body.name is not None:
        payload_request["name"] = body.name.strip()
    if body.ignored is not None:
        payload_request["ignored"] = bool(body.ignored)
    return enqueue(
        request,
        sess,
        kind="device.update",
        endpoint=f"PATCH /api/v1/devices/{device_id}",
        payload=payload_request,
        idem_key=request.headers.get("Idempotency-Key"),
    )


@router.post("/devices/{target_id}/merge")
def merge_device(target_id: str, body: MergeRequest, request: Request, sess=Depends(csrf_session)):
    if target_id == body.sourceId:
        raise Problem("field_invalid", "a device cannot be merged into itself")
    _not_found_if_device_missing(request, target_id)
    _not_found_if_device_missing(request, body.sourceId)
    return enqueue(
        request,
        sess,
        kind="device.merge",
        endpoint=f"POST /api/v1/devices/{target_id}/merge",
        payload={"targetId": target_id, "sourceId": body.sourceId},
        idem_key=request.headers.get("Idempotency-Key"),
    )


@router.post("/devices/{source_id}/split")
def split_device(source_id: str, body: SplitRequest, request: Request, sess=Depends(csrf_session)):
    if not body.name.strip():
        raise Problem("field_invalid", "name must not be empty")
    if body.kind and body.kind not in ALLOWED_KINDS:
        raise Problem("field_invalid", "kind is not one of the supported device kinds")
    _not_found_if_device_missing(request, source_id)
    with read_app(request) as conn:
        iface = conn.execute(
            "SELECT id FROM interfaces WHERE id = ? AND device_id = ?",
            (body.interfaceId, source_id),
        ).fetchone()
    if iface is None:
        raise Problem("not_found", "interface not found on this device")
    payload = {"sourceId": source_id, "interfaceId": body.interfaceId, "name": body.name.strip()}
    if body.kind:
        payload["kind"] = body.kind
    return enqueue(
        request,
        sess,
        kind="device.split",
        endpoint=f"POST /api/v1/devices/{source_id}/split",
        payload=payload,
        idem_key=request.headers.get("Idempotency-Key"),
    )


def _validate_declaration(body: ForwardDeclaration) -> dict:
    if body.direction not in ("remote", "local"):
        raise Problem("field_invalid", "direction must be remote or local")
    if body.protocol not in ("tcp", "http"):
        raise Problem("field_invalid", "protocol must be tcp or http")
    error = validate_bind(body.bindAddr, body.bindPort)
    if error:
        raise Problem("field_invalid", error)
    error = validate_target(body.targetPort)
    if error:
        raise Problem("field_invalid", error)
    if not (body.targetHost or "").strip():
        raise Problem("field_invalid", "targetHost must not be empty")
    return {
        "deviceId": body.deviceId,
        "direction": body.direction,
        "bindAddr": body.bindAddr,
        "bindPort": int(body.bindPort),
        "targetHost": body.targetHost.strip(),
        "targetPort": int(body.targetPort),
        "protocol": body.protocol,
        "enabled": bool(body.enabled),
    }


@router.post("/forwards/dry-run")
def dry_run(body: ForwardDeclaration, request: Request, sess=Depends(csrf_session)):
    settings = settings_of(request)
    declaration = _validate_declaration(body)
    _not_found_if_device_missing(request, body.deviceId)
    with read_app(request) as conn:
        existing = conn.execute(
            "SELECT f.*, d.name AS device_name FROM forwards f JOIN devices d ON d.id = f.device_id"
            " WHERE f.bind_addr = ? AND f.bind_port = ?",
            (declaration["bindAddr"], declaration["bindPort"]),
        ).fetchone()
        if existing is not None:
            raise Problem(
                "conflict",
                f"{declaration['bindAddr']}:{declaration['bindPort']} is already declared by "
                f"forward {existing['id']} ({existing['device_name']}).",
            )
        listener = conn.execute(
            "SELECT * FROM listeners WHERE bind_addr = ? AND port = ?",
            (declaration["bindAddr"], declaration["bindPort"]),
        ).fetchone()

    observed = repository.listener_view(listener) if listener is not None else None
    collision = None
    if observed is not None:
        collision = {
            "kind": "observed",
            "reason": "an SSH listener is already bound to this address",
            "listener": observed,
        }
    lines = diff_lines(declaration, observed, collision)
    return {
        "ok": collision is None,
        "collision": collision,
        "declaration": declaration,
        "listener": observed,
        "diff": lines,
        "snippet": snippet(
            declaration["bindPort"],
            declaration["targetHost"],
            declaration["targetPort"],
            settings.ssh_user,
            settings.vps_host,
        ),
        "termius": termius(
            declaration["bindPort"],
            declaration["targetHost"],
            declaration["targetPort"],
            settings.vps_host,
        ),
    }


@router.post("/forwards")
def create_forward(body: ForwardDeclaration, request: Request, sess=Depends(csrf_session)):
    declaration = _validate_declaration(body)
    _not_found_if_device_missing(request, body.deviceId)
    with read_app(request) as conn:
        duplicate = conn.execute(
            "SELECT id FROM forwards WHERE bind_addr = ? AND bind_port = ?",
            (declaration["bindAddr"], declaration["bindPort"]),
        ).fetchone()
    if duplicate is not None:
        raise Problem(
            "conflict",
            f"a forward is already declared on {declaration['bindAddr']}:{declaration['bindPort']}",
        )
    return enqueue(
        request,
        sess,
        kind="forward.create",
        endpoint="POST /api/v1/forwards",
        payload=declaration,
        idem_key=request.headers.get("Idempotency-Key"),
    )


def _forward_exists(request: Request, forward_id: str) -> None:
    with read_app(request) as conn:
        row = conn.execute("SELECT id FROM forwards WHERE id = ?", (forward_id,)).fetchone()
    if row is None:
        raise Problem("not_found", f"forward {forward_id} does not exist")


@router.post("/forwards/{forward_id}/verify")
def verify(forward_id: str, request: Request, sess=Depends(csrf_session)):
    _forward_exists(request, forward_id)
    return enqueue(
        request,
        sess,
        kind="forward.verify",
        endpoint=f"POST /api/v1/forwards/{forward_id}/verify",
        payload={"forwardId": forward_id},
        routing_key="forward.verify",
        idem_key=request.headers.get("Idempotency-Key"),
    )


@router.post("/forwards/{forward_id}/disable")
def disable(forward_id: str, request: Request, sess=Depends(csrf_session)):
    _forward_exists(request, forward_id)
    return enqueue(
        request,
        sess,
        kind="forward.disable",
        endpoint=f"POST /api/v1/forwards/{forward_id}/disable",
        payload={"forwardId": forward_id},
        idem_key=request.headers.get("Idempotency-Key"),
    )


@router.delete("/forwards/{forward_id}")
def delete(forward_id: str, request: Request, sess=Depends(csrf_session)):
    _forward_exists(request, forward_id)
    return enqueue(
        request,
        sess,
        kind="forward.delete",
        endpoint=f"DELETE /api/v1/forwards/{forward_id}",
        payload={"forwardId": forward_id},
        idem_key=request.headers.get("Idempotency-Key"),
    )


@router.get("/commands/{command_id}")
def get_command(command_id: str, request: Request, sess=Depends(session)):
    with jobs_db(request) as jobs:
        row = jobs.execute("SELECT * FROM commands WHERE id = ?", (command_id,)).fetchone()
    if row is None:
        raise Problem("not_found", f"command {command_id} does not exist")
    return repository.command_view(row)


def _authenticate_device(request: Request, conn) -> dict:
    token = request.headers.get("X-Device-Token")
    if not token:
        raise Problem("unauthenticated", "X-Device-Token is required.")
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    rows = conn.execute(
        "SELECT id, device_id, identifier, secret_hash FROM device_credentials"
        " WHERE kind = 'ingest_token' AND secret_hash IS NOT NULL"
    ).fetchall()
    import hmac

    matched = None
    for row in rows:
        if hmac.compare_digest(digest, row["secret_hash"]):
            matched = row
    if matched is None:
        raise Problem("unauthenticated", "The device token is not valid.")
    return {
        "credentialId": matched["id"],
        "deviceId": matched["device_id"],
        "identifier": matched["identifier"],
    }


def _enqueue_ingest(
    request: Request,
    *,
    endpoint: str,
    body: dict,
    credential: dict,
    routing_key: str,
    kind: str,
    idem_key: str | None,
) -> JSONResponse:
    digest = payload_hash({"kind": kind, "payload": body})
    with read_app(request) as app_conn:
        received_at = repository.demo_iso(app_conn)
    with jobs_db(request) as jobs:
        replay = _replay(request, jobs, endpoint, idem_key, digest)
        if replay is not None:
            return replay
        command_id = new_ulid()
        now = iso_now()
        jobs.execute(
            "INSERT INTO commands(id, kind, endpoint, status, request_json, result_json,"
            " problem_json, created_at, updated_at) VALUES(?, ?, ?, 'queued', ?, NULL, NULL, ?, ?)",
            (command_id, kind, endpoint, json.dumps(body, separators=(",", ":")), now, now),
        )
        publish(
            jobs,
            routing_key,
            {
                "commandId": command_id,
                "body": body,
                "receivedAt": received_at,
                "credential": credential,
            },
        )
        return _finish(jobs=jobs, command_id=command_id, endpoint=endpoint, idem_key=idem_key, digest=digest)


@router.post("/ingest/scan")
def ingest_scan(body: dict, request: Request):
    if not isinstance(body.get("hosts"), list):
        raise Problem("field_invalid", "hosts must be a list")
    if not all(isinstance(host, dict) for host in body["hosts"]):
        raise Problem("field_invalid", "each host must be an object")
    with read_app(request) as conn:
        credential = _authenticate_device(request, conn)
    return _enqueue_ingest(
        request,
        endpoint="POST /api/v1/ingest/scan",
        body=body,
        credential=credential,
        routing_key="ingest.scan",
        kind="ingest.scan",
        idem_key=request.headers.get("Idempotency-Key"),
    )


@router.post("/ingest/agent")
def ingest_agent(body: dict, request: Request):
    if not isinstance(body.get("interfaces"), list):
        raise Problem("field_invalid", "interfaces must be a list")
    if not all(isinstance(item, dict) for item in body["interfaces"]):
        raise Problem("field_invalid", "each interface must be an object")
    with read_app(request) as conn:
        credential = _authenticate_device(request, conn)
    return _enqueue_ingest(
        request,
        endpoint="POST /api/v1/ingest/agent",
        body=body,
        credential=credential,
        routing_key="ingest.agent",
        kind="ingest.agent",
        idem_key=request.headers.get("Idempotency-Key"),
    )
