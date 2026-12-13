"""Mutation endpoints: enqueue commands, never write app.db directly."""

from __future__ import annotations

import json
import sqlite3

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from homelab_atlas.api.auth import csrf_session, current_session
from homelab_atlas.api.deps import ApiContext, get_app_db, get_context, get_jobs_db
from homelab_atlas.api.problems import Problem
from homelab_atlas.api.schemas import (
    DevicePatch,
    ForwardDeclaration,
    MergeRequest,
    SplitRequest,
)
from homelab_atlas.broker import command_log
from homelab_atlas.broker.publish import publish
from homelab_atlas.broker.topology import ROUTING_COMMAND
from homelab_atlas.core.forwards import diff_lines, ssh_snippet, termius_fields
from homelab_atlas.core.ids import new_id
from homelab_atlas.core.time import iso_now
from homelab_atlas.store import repository as repo

router = APIRouter(prefix="/api/v1", tags=["commands"])


# ---------------------------------------------------------------------------
# command plumbing
# ---------------------------------------------------------------------------
def enqueue(
    jobs: sqlite3.Connection,
    *,
    kind: str,
    endpoint: str,
    request_body: dict,
    routing_key: str = ROUTING_COMMAND,
) -> str:
    command_id = new_id("cmd")
    at = iso_now()
    jobs.execute(
        "INSERT INTO commands(id, kind, endpoint, status, request_json, result_json, "
        "problem_json, created_at, updated_at) VALUES (?, ?, ?, 'queued', ?, NULL, NULL, ?, ?)",
        (command_id, kind, endpoint, json.dumps(request_body, separators=(",", ":"), sort_keys=True), at, at),
    )
    jobs.commit()
    publish(jobs, routing_key, {"commandId": command_id, "kind": kind, "request": request_body})
    return command_id


def _respond(request: Request, jobs: sqlite3.Connection, body: dict, builder, status_code: int = 202) -> JSONResponse:
    endpoint = f"{request.method} {request.url.path}"
    key = request.headers.get("Idempotency-Key")
    digest = command_log.request_hash(request.method, request.url.path, body)
    if key:
        row = command_log.lookup(jobs, endpoint, key)
        if row is not None:
            if row["request_hash"] != digest:
                raise Problem(
                    409,
                    "conflict",
                    "This Idempotency-Key was already used with a different request body",
                )
            return JSONResponse(json.loads(row["response_json"]), status_code=status_code)
    response = builder()
    if key:
        command_log.remember(jobs, endpoint, key, digest, response)
    return JSONResponse(response, status_code=status_code)


# ---------------------------------------------------------------------------
# devices
# ---------------------------------------------------------------------------
@router.patch("/devices/{device_id}")
def patch_device(
    device_id: str,
    body: DevicePatch,
    request: Request,
    conn: sqlite3.Connection = Depends(get_app_db),
    jobs: sqlite3.Connection = Depends(get_jobs_db),
    session=Depends(csrf_session),
) -> JSONResponse:
    if repo.get_device(conn, device_id) is None:
        raise Problem(404, "not_found", f"Device {device_id} was not found")
    payload = {"deviceId": device_id, "name": body.name, "ignored": body.ignored}

    def build() -> dict:
        return {
            "commandId": enqueue(
                jobs,
                kind="device.update",
                endpoint=f"PATCH /api/v1/devices/{device_id}",
                request_body=payload,
            )
        }

    return _respond(request, jobs, payload, build)


@router.post("/devices/{target_id}/merge")
def merge_device(
    target_id: str,
    body: MergeRequest,
    request: Request,
    conn: sqlite3.Connection = Depends(get_app_db),
    jobs: sqlite3.Connection = Depends(get_jobs_db),
    session=Depends(csrf_session),
) -> JSONResponse:
    if target_id == body.sourceId:
        raise Problem(422, "field_invalid", "A device cannot be merged into itself")
    if repo.get_device(conn, target_id) is None:
        raise Problem(404, "not_found", f"Device {target_id} was not found")
    if repo.get_device(conn, body.sourceId) is None:
        raise Problem(404, "not_found", f"Device {body.sourceId} was not found")
    payload = {"targetId": target_id, "sourceId": body.sourceId}

    def build() -> dict:
        return {
            "commandId": enqueue(
                jobs,
                kind="device.merge",
                endpoint=f"POST /api/v1/devices/{target_id}/merge",
                request_body=payload,
            )
        }

    return _respond(request, jobs, payload, build)


@router.post("/devices/{source_id}/split")
def split_device(
    source_id: str,
    body: SplitRequest,
    request: Request,
    conn: sqlite3.Connection = Depends(get_app_db),
    jobs: sqlite3.Connection = Depends(get_jobs_db),
    session=Depends(csrf_session),
) -> JSONResponse:
    if repo.get_device(conn, source_id) is None:
        raise Problem(404, "not_found", f"Device {source_id} was not found")
    iface = conn.execute(
        "SELECT id FROM interfaces WHERE id = ? AND device_id = ?", (body.interfaceId, source_id)
    ).fetchone()
    if iface is None:
        raise Problem(404, "not_found", f"Interface {body.interfaceId} was not found on {source_id}")
    payload = {
        "sourceId": source_id,
        "interfaceId": body.interfaceId,
        "name": body.name,
        "kind": body.kind,
    }

    def build() -> dict:
        return {
            "commandId": enqueue(
                jobs,
                kind="device.split",
                endpoint=f"POST /api/v1/devices/{source_id}/split",
                request_body=payload,
            )
        }

    return _respond(request, jobs, payload, build)


# ---------------------------------------------------------------------------
# forwards
# ---------------------------------------------------------------------------
def _identity(conn: sqlite3.Connection, ctx: ApiContext) -> tuple[str, str]:
    vps = repo.get_setting(conn, "vps_host", ctx.settings.vps_host) or ctx.settings.vps_host
    user = repo.get_setting(conn, "ssh_user", ctx.settings.ssh_user) or ctx.settings.ssh_user
    return vps, user


def _listener_at(conn: sqlite3.Connection, bind_addr: str, port: int) -> dict | None:
    row = conn.execute(
        "SELECT l.*, s.source_ip AS source_ip, s.started_at AS started_at "
        "FROM listeners l LEFT JOIN ssh_sessions s ON s.id = l.session_id "
        "WHERE l.bind_addr = ? AND l.port = ?",
        (bind_addr, port),
    ).fetchone()
    if row is None:
        return None
    return {
        "bindAddr": row["bind_addr"],
        "port": row["port"],
        "pid": row["pid"],
        "sshUser": row["ssh_user"],
        "sessionId": row["session_id"],
        "observedAt": row["observed_at"],
        "sourceIp": row["source_ip"],
        "startedAt": row["started_at"],
    }


@router.post("/forwards/dry-run")
def dry_run(
    body: ForwardDeclaration,
    conn: sqlite3.Connection = Depends(get_app_db),
    ctx: ApiContext = Depends(get_context),
    session=Depends(csrf_session),
) -> dict:
    declaration = body.model_dump()
    if repo.get_device(conn, body.deviceId) is None:
        raise Problem(422, "field_invalid", f"Device {body.deviceId} was not found")
    existing = conn.execute(
        "SELECT id, device_id FROM forwards WHERE bind_addr = ? AND bind_port = ?",
        (body.bindAddr, body.bindPort),
    ).fetchone()
    if existing:
        raise Problem(
            409,
            "conflict",
            f"{body.bindAddr}:{body.bindPort} is already declared by forward {existing['id']}",
            extra={
                "collision": {
                    "kind": "declared",
                    "bindAddr": body.bindAddr,
                    "bindPort": body.bindPort,
                    "forwardId": existing["id"],
                    "deviceId": existing["device_id"],
                }
            },
        )
    listener = _listener_at(conn, body.bindAddr, body.bindPort)
    collision = None
    if listener:
        collision = {
            "kind": "observed",
            "bindAddr": body.bindAddr,
            "bindPort": body.bindPort,
            "sessionId": listener["sessionId"],
            "sshUser": listener["sshUser"],
        }
    vps_host, ssh_user = _identity(conn, ctx)
    return {
        "ok": True,
        "collision": collision,
        "declaration": declaration,
        "listener": listener,
        "diff": diff_lines(declaration, listener, collision),
        "snippet": ssh_snippet(declaration, ssh_user, vps_host),
        "termius": termius_fields(declaration, vps_host),
    }


@router.post("/forwards")
def create_forward(
    body: ForwardDeclaration,
    request: Request,
    conn: sqlite3.Connection = Depends(get_app_db),
    jobs: sqlite3.Connection = Depends(get_jobs_db),
    session=Depends(csrf_session),
) -> JSONResponse:
    if repo.get_device(conn, body.deviceId) is None:
        raise Problem(422, "field_invalid", f"Device {body.deviceId} was not found")
    existing = conn.execute(
        "SELECT id FROM forwards WHERE bind_addr = ? AND bind_port = ?",
        (body.bindAddr, body.bindPort),
    ).fetchone()
    if existing:
        raise Problem(
            409,
            "conflict",
            f"{body.bindAddr}:{body.bindPort} is already declared by forward {existing['id']}",
        )
    payload = body.model_dump()

    def build() -> dict:
        return {
            "commandId": enqueue(
                jobs,
                kind="forward.create",
                endpoint="POST /api/v1/forwards",
                request_body=payload,
            )
        }

    return _respond(request, jobs, payload, build)


def _forward_or_404(conn: sqlite3.Connection, forward_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM forwards WHERE id = ?", (forward_id,)).fetchone()
    if row is None:
        raise Problem(404, "not_found", f"Forward {forward_id} was not found")
    return row


@router.post("/forwards/{forward_id}/verify")
def verify_forward(
    forward_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(get_app_db),
    jobs: sqlite3.Connection = Depends(get_jobs_db),
    session=Depends(csrf_session),
) -> JSONResponse:
    _forward_or_404(conn, forward_id)
    payload = {"forwardId": forward_id}

    def build() -> dict:
        return {
            "commandId": enqueue(
                jobs,
                kind="forward.verify",
                endpoint=f"POST /api/v1/forwards/{forward_id}/verify",
                request_body=payload,
            )
        }

    return _respond(request, jobs, payload, build)


@router.post("/forwards/{forward_id}/disable")
def disable_forward(
    forward_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(get_app_db),
    jobs: sqlite3.Connection = Depends(get_jobs_db),
    session=Depends(csrf_session),
) -> JSONResponse:
    _forward_or_404(conn, forward_id)
    payload = {"forwardId": forward_id}

    def build() -> dict:
        return {
            "commandId": enqueue(
                jobs,
                kind="forward.disable",
                endpoint=f"POST /api/v1/forwards/{forward_id}/disable",
                request_body=payload,
            )
        }

    return _respond(request, jobs, payload, build)


@router.delete("/forwards/{forward_id}")
def delete_forward(
    forward_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(get_app_db),
    jobs: sqlite3.Connection = Depends(get_jobs_db),
    session=Depends(csrf_session),
) -> JSONResponse:
    _forward_or_404(conn, forward_id)
    payload = {"forwardId": forward_id}

    def build() -> dict:
        return {
            "commandId": enqueue(
                jobs,
                kind="forward.delete",
                endpoint=f"DELETE /api/v1/forwards/{forward_id}",
                request_body=payload,
            )
        }

    return _respond(request, jobs, payload, build)


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------
@router.get("/commands/{command_id}")
def get_command(
    command_id: str,
    jobs: sqlite3.Connection = Depends(get_jobs_db),
    session=Depends(current_session),
) -> dict:
    row = jobs.execute("SELECT * FROM commands WHERE id = ?", (command_id,)).fetchone()
    if row is None:
        raise Problem(404, "not_found", f"Command {command_id} was not found")
    return repo.command_row(row)
