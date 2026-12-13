"""Read-only API routes."""

from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from homelab_atlas import __version__
from homelab_atlas.api.auth import current_session
from homelab_atlas.api.deps import ApiContext, get_app_db, get_context, get_jobs_db
from homelab_atlas.api.problems import Problem
from homelab_atlas.broker.claim import queue_stats
from homelab_atlas.store import repository as repo

router = APIRouter(prefix="/api/v1", tags=["reads"])


# ---------------------------------------------------------------------------
# opaque cursors
# ---------------------------------------------------------------------------
def _scope(scope_kind: str, **parts: Any) -> str:
    raw = json.dumps({"kind": scope_kind, **parts}, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _encode_cursor(kind: str, scope: str, key: dict) -> str:
    payload = {"v": 1, "k": kind, "s": scope, "key": key}
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _decode_cursor(raw: str, kind: str, scope: str) -> dict:
    try:
        padded = raw + "=" * (-len(raw) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded))
    except (ValueError, TypeError, json.JSONDecodeError):
        raise Problem(422, "invalid_cursor", "The cursor is not valid base64url JSON")
    if (
        not isinstance(payload, dict)
        or payload.get("v") != 1
        or payload.get("k") != kind
        or payload.get("s") != scope
        or not isinstance(payload.get("key"), dict)
    ):
        raise Problem(422, "invalid_cursor", "The cursor belongs to a different query")
    return payload["key"]


def _device_key(item: dict, sort: str) -> dict:
    if sort == "name":
        return {"name": item["name"].lower(), "id": item["id"]}
    if sort == "state":
        rank = {"online": 0, "offline": 1, "unknown": 2}
        return {"rank": rank.get(item["state"], 3), "ls": item["lastSeen"], "id": item["id"]}
    return {"ls": item["lastSeen"], "id": item["id"]}


def _require_keys(key: dict, names: tuple[str, ...]) -> None:
    if not all(name in key for name in names):
        raise Problem(422, "invalid_cursor", "The cursor is missing its sort key")


def _device_after(item: dict, key: dict, sort: str) -> bool:
    if sort == "name":
        return (item["name"].lower(), item["id"]) > (key["name"], key["id"])
    if sort == "state":
        rank = {"online": 0, "offline": 1, "unknown": 2}.get(item["state"], 3)
        item_key = (rank, _neg(item["lastSeen"]), _neg(item["id"]))
        cursor_key = (key["rank"], _neg(key["ls"]), _neg(key["id"]))
        return item_key > cursor_key
    return (item["lastSeen"], item["id"]) < (key["ls"], key["id"])


def _neg(value: str) -> tuple:
    return tuple(-ord(ch) for ch in value)


# ---------------------------------------------------------------------------
# devices
# ---------------------------------------------------------------------------
@router.get("/devices")
def devices(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    q: str | None = None,
    state: str | None = None,
    segment: str | None = None,
    kind: str | None = None,
    sort: str = Query("last_seen", pattern="^(last_seen|name|state)$"),
    conn: sqlite3.Connection = Depends(get_app_db),
    session=Depends(current_session),
) -> dict:
    if state and state not in {"online", "offline", "unknown"}:
        raise Problem(422, "field_invalid", "state must be online, offline or unknown")
    if segment and segment not in {"home", "vps", "other"}:
        raise Problem(422, "field_invalid", "segment must be home, vps or other")
    scope = _scope(
        "devices", q=q or "", state=state or "", segment=segment or "", kind=kind or "", sort=sort
    )
    items = repo.list_devices(
        conn, query=q, state=state, segment=segment, kind=kind, sort=sort
    )
    start = 0
    if cursor:
        key = _decode_cursor(cursor, "devices", scope)
        if sort == "name":
            _require_keys(key, ("name", "id"))
        elif sort == "state":
            _require_keys(key, ("rank", "ls", "id"))
        else:
            _require_keys(key, ("ls", "id"))
        for index, item in enumerate(items):
            if item["id"] == key.get("id"):
                start = index + 1
                break
        else:
            start = next(
                (i for i, item in enumerate(items) if _device_after(item, key, sort)),
                len(items),
            )
    page = items[start : start + limit]
    next_cursor = None
    if page and start + limit < len(items):
        last = page[-1]
        next_cursor = _encode_cursor("devices", scope, _device_key(last, sort))
    return {"items": page, "nextCursor": next_cursor, "total": len(items)}


@router.get("/devices/{device_id}")
def device_detail(
    device_id: str,
    conn: sqlite3.Connection = Depends(get_app_db),
    ctx: ApiContext = Depends(get_context),
    session=Depends(current_session),
) -> dict:
    vps_host, ssh_user = _forward_identity(conn, ctx)
    detail = repo.get_device_detail(conn, device_id, vps_host=vps_host, ssh_user=ssh_user)
    if detail is None:
        raise Problem(404, "not_found", f"Device {device_id} was not found")
    return detail


# ---------------------------------------------------------------------------
# forwards
# ---------------------------------------------------------------------------
def _forward_identity(conn: sqlite3.Connection, ctx: ApiContext) -> tuple[str, str]:
    vps_host = repo.get_setting(conn, "vps_host", ctx.settings.vps_host) or ctx.settings.vps_host
    ssh_user = repo.get_setting(conn, "ssh_user", ctx.settings.ssh_user) or ctx.settings.ssh_user
    return vps_host, ssh_user


@router.get("/forwards")
def forwards(
    deviceId: str | None = None,
    conn: sqlite3.Connection = Depends(get_app_db),
    ctx: ApiContext = Depends(get_context),
    session=Depends(current_session),
) -> dict:
    vps_host, ssh_user = _forward_identity(conn, ctx)
    return repo.list_forwards(conn, device_id=deviceId, vps_host=vps_host, ssh_user=ssh_user)


@router.get("/forwards/{forward_id}")
def forward_detail(
    forward_id: str,
    conn: sqlite3.Connection = Depends(get_app_db),
    ctx: ApiContext = Depends(get_context),
    session=Depends(current_session),
) -> dict:
    vps_host, ssh_user = _forward_identity(conn, ctx)
    detail = repo.get_forward_detail(conn, forward_id, vps_host=vps_host, ssh_user=ssh_user)
    if detail is None:
        raise Problem(404, "not_found", f"Forward {forward_id} was not found")
    return detail


# ---------------------------------------------------------------------------
# collectors / audit / status
# ---------------------------------------------------------------------------
@router.get("/collectors")
def collectors(
    conn: sqlite3.Connection = Depends(get_app_db),
    session=Depends(current_session),
) -> dict:
    return repo.list_collectors(conn)


@router.get("/audit")
def audit(
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    entity: str | None = None,
    action: str | None = None,
    conn: sqlite3.Connection = Depends(get_app_db),
    session=Depends(current_session),
) -> dict:
    scope = _scope("audit", entity=entity or "", action=action or "")
    all_items = repo.list_audit(conn, entity=entity, action=action)
    start = 0
    if cursor:
        key = _decode_cursor(cursor, "audit", scope)
        _require_keys(key, ("at", "id"))
        for index, item in enumerate(all_items):
            if item["id"] == key.get("id"):
                start = index + 1
                break
        else:
            start = next(
                (
                    i
                    for i, item in enumerate(all_items)
                    if (item["at"], item["id"]) < (key["at"], key["id"])
                ),
                len(all_items),
            )
    page = all_items[start : start + limit]
    next_cursor = None
    if page and start + limit < len(all_items):
        last = page[-1]
        next_cursor = _encode_cursor(
            "audit", scope, {"at": last["at"], "id": last["id"]}
        )
    return {"items": page, "nextCursor": next_cursor, "total": len(all_items)}


@router.get("/status")
def status(
    conn: sqlite3.Connection = Depends(get_app_db),
    jobs: sqlite3.Connection = Depends(get_jobs_db),
    ctx: ApiContext = Depends(get_context),
    session=Depends(current_session),
) -> dict:
    return {
        "online": True,
        "appVersion": __version__,
        "libraryRoot": str(ctx.paths.root),
        "retrySeconds": 15,
        "demoClockOffsetSeconds": repo.demo_offset(conn),
        "seats": ctx.registry.snapshot(),
        "queues": queue_stats(jobs),
        "counts": repo.dashboard_counts(conn),
    }
