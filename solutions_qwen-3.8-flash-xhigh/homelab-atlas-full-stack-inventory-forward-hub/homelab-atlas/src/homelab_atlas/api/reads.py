"""Read-only API endpoints. app.db is opened read-only for every request."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import timedelta

from fastapi import APIRouter, Depends, Query, Request

from homelab_atlas import __version__
from homelab_atlas.api.deps import jobs_db, read_app, settings_of, session
from homelab_atlas.api.problems import Problem
from homelab_atlas.broker.claim import queue_depths
from homelab_atlas.core.time import parse_iso, utc_now_ms
from homelab_atlas.store import repository
from homelab_atlas.store.repository import (
    all_forwards,
    audit_entry,
    collector_views,
    device_events,
    device_interfaces,
    device_services,
    forward_view,
    get_device,
    status_counts,
    unknown_listeners,
)

router = APIRouter()

DEVICE_SORTS = {"last_seen", "name", "state"}
VALID_STATES = {"online", "offline", "unknown"}
VALID_SEGMENTS = {"home", "vps", "other"}
VALID_KINDS = {"phone", "printer", "laptop", "server", "vps", "shelly", "iot", "other", "unknown"}
_STATE_ORDER = {"online": 0, "offline": 1, "unknown": 2}


def _scope(*parts) -> str:
    blob = json.dumps(parts, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:20]


def _encode_cursor(kind: str, scope: str, key: dict, item_id) -> str:
    payload = {"v": 1, "k": kind, "s": scope, "key": key, "id": item_id}
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str, kind: str, scope: str) -> dict:
    try:
        padding = "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(cursor + padding)
        payload = json.loads(raw)
    except Exception as exc:
        raise Problem("invalid_cursor", "cursor is not a valid opaque cursor") from exc
    if payload.get("v") != 1 or payload.get("k") != kind:
        raise Problem("invalid_cursor", "cursor does not belong to this list")
    if payload.get("s") != scope:
        raise Problem("invalid_cursor", "cursor was issued for a different query")
    if "key" not in payload or "id" not in payload:
        raise Problem("invalid_cursor", "cursor is incomplete")
    return payload


def _ts(value: str | None) -> float:
    parsed = parse_iso(value)
    return parsed.timestamp() if parsed else 0.0


def _after_device(device: dict, sort: str, key: dict, item_id: str) -> bool:
    if sort == "name":
        return (device["name"].lower(), device["id"]) > (key["name"], item_id)
    if sort == "state":
        current = (_STATE_ORDER.get(device["state"], 9), -_ts(device["lastSeen"]), device["id"])
        return current > (int(key["o"]), float(key["neg"]), item_id)
    return (device["lastSeen"], device["id"]) < (key["ls"], item_id)


def _device_key(device: dict, sort: str) -> dict:
    if sort == "name":
        return {"name": device["name"].lower()}
    if sort == "state":
        return {"o": _STATE_ORDER.get(device["state"], 9), "neg": -_ts(device["lastSeen"])}
    return {"ls": device["lastSeen"]}


@router.get("/health")
def health():
    return {"status": "ok", "version": __version__}


@router.get("/status")
def status(request: Request, sess=Depends(session)):
    settings = settings_of(request)
    with read_app(request) as conn:
        counts = status_counts(conn)
        demo_offset = int(repository.get_setting(conn, "demo_clock_offset_s", "0") or 0)
    with jobs_db(request) as jobs:
        queues = queue_depths(jobs)
        seats = [
            {
                "name": row["seat"],
                "state": row["state"],
                "pid": row["pid"],
                "since": row["since"],
                "restarts": row["restarts"],
                "detail": row["detail"],
                "heartbeatAt": row["heartbeat_at"],
            }
            for row in jobs.execute("SELECT * FROM seat_state ORDER BY seat").fetchall()
        ]
    return {
        "online": True,
        "appVersion": __version__,
        "libraryRoot": str(settings.library_root),
        "retrySeconds": 15,
        "demoClockOffsetSeconds": demo_offset,
        "seats": seats,
        "queues": queues,
        "counts": counts,
    }


@router.get("/devices")
def devices(
    request: Request,
    q: str | None = None,
    state: str | None = None,
    segment: str | None = None,
    kind: str | None = None,
    sort: str = "last_seen",
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    includeIgnored: bool = False,
    sess=Depends(session),
):
    if state and state not in VALID_STATES:
        raise Problem("field_invalid", "state filter must be online, offline or unknown")
    if segment and segment not in VALID_SEGMENTS:
        raise Problem("field_invalid", "segment filter must be home, vps or other")
    if kind and kind not in VALID_KINDS:
        raise Problem("field_invalid", "unknown kind filter")
    sort = {"lastSeen": "last_seen", "lastseen": "last_seen"}.get(sort, sort)
    if sort not in DEVICE_SORTS:
        raise Problem("field_invalid", "sort must be last_seen, name or state")
    scope = _scope("devices", q or "", state or "", segment or "", kind or "", sort, bool(includeIgnored))
    with read_app(request) as conn:
        items = repository.filter_devices(
            repository.load_devices(conn),
            q=q,
            state=state,
            segment=segment,
            kind=kind,
            include_ignored=includeIgnored,
        )
    items = repository.sort_devices(items, sort)
    if cursor:
        payload = _decode_cursor(cursor, "devices", scope)
        items = [d for d in items if _after_device(d, sort, payload["key"], payload["id"])]
    page = items[:limit]
    next_cursor = None
    if len(items) > limit and page:
        last = page[-1]
        next_cursor = _encode_cursor("devices", scope, _device_key(last, sort), last["id"])
    return {"items": page, "nextCursor": next_cursor}


@router.get("/devices/{device_id}")
def device_detail(device_id: str, request: Request, sess=Depends(session)):
    settings = settings_of(request)
    with read_app(request) as conn:
        device = get_device(conn, device_id)
        if device is None:
            raise Problem("not_found", f"device {device_id} does not exist")
        interfaces = device_interfaces(conn, device_id)
        services = device_services(conn, device_id)
        forwards = repository.forwards_for_device(
            conn, device_id, vps_host=settings.vps_host, ssh_user=settings.ssh_user
        )
        events = device_events(conn, device_id)
        now = utc_now_ms()
        offset = int(repository.get_setting(conn, "demo_clock_offset_s", "0") or 0)
        now = now + timedelta(seconds=offset)
        from homelab_atlas.core.presence import is_intermittent

        header = {
            "id": device["id"],
            "name": device["name"],
            "kind": device["kind"],
            "state": device["state"],
            "ignored": bool(device["ignored"]),
            "notes": device["notes"],
            "segment": _intersect([i["segment"] for i in interfaces]),
            "firstSeen": min((i["firstSeen"] for i in interfaces), default=device["created_at"]),
            "lastSeen": max((i["lastSeen"] for i in interfaces), default=device["updated_at"]),
            "needsReview": any(float(i["confidence"]) < 0.999 for i in interfaces),
            "intermittent": is_intermittent(
                device["state"] == "online",
                [
                    {
                        "network_type": i["type"],
                        "last_seen": i["lastSeen"],
                    }
                    for i in interfaces
                ],
                now,
            ),
        }
    return {
        "device": header,
        "interfaces": interfaces,
        "services": services,
        "forwards": forwards,
        "events": events,
    }


def _intersect(values: list[str]) -> str:
    for candidate in ("home", "vps", "other"):
        if candidate in values:
            return candidate
    return "other"


@router.get("/forwards")
def forwards(request: Request, deviceId: str | None = None, sess=Depends(session)):
    settings = settings_of(request)
    with read_app(request) as conn:
        if deviceId and get_device(conn, deviceId) is None:
            raise Problem("not_found", f"device {deviceId} does not exist")
        items = all_forwards(
            conn, device_id=deviceId, vps_host=settings.vps_host, ssh_user=settings.ssh_user
        )
        unknown = unknown_listeners(conn)
    return {"items": items, "unknownListeners": unknown}


@router.get("/forwards/{forward_id}")
def forward_detail(forward_id: str, request: Request, sess=Depends(session)):
    settings = settings_of(request)
    with read_app(request) as conn:
        row = conn.execute(
            "SELECT f.*, d.name AS device_name FROM forwards f JOIN devices d ON d.id = f.device_id"
            " WHERE f.id = ?",
            (forward_id,),
        ).fetchone()
        if row is None:
            raise Problem("not_found", f"forward {forward_id} does not exist")
        view = forward_view(
            conn, row, vps_host=settings.vps_host, ssh_user=settings.ssh_user
        )
        listeners = [
            repository.listener_view(item)
            for item in conn.execute(
                "SELECT * FROM listeners WHERE bind_addr = ? AND port = ?",
                (row["bind_addr"], row["bind_port"]),
            ).fetchall()
        ]
    return {
        "forward": view,
        "listeners": listeners,
        "snippet": view["snippet"],
        "termius": view["termius"],
    }


@router.get("/collectors")
def collectors(request: Request, sess=Depends(session)):
    with read_app(request) as conn:
        items, banner = collector_views(conn)
    return {"items": items, "banner": banner}


@router.get("/audit")
def audit(
    request: Request,
    entity: str | None = None,
    action: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    sess=Depends(session),
):
    scope = _scope("audit", entity or "", action or "")
    clauses = []
    params: list = []
    if entity:
        clauses.append("entity = ?")
        params.append(entity)
    if action:
        clauses.append("action = ?")
        params.append(action)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with read_app(request) as conn:
        all_rows = conn.execute(
            f"SELECT * FROM audit {where} ORDER BY at DESC, id DESC", params
        ).fetchall()
        rows = [dict(row) for row in all_rows]
    if cursor:
        payload = _decode_cursor(cursor, "audit", scope)
        key_at = payload["key"]["at"]
        key_id = int(payload["id"])
        rows = [r for r in rows if (r["at"], int(r["id"])) < (key_at, key_id)]
    page_rows = rows[:limit]
    next_cursor = None
    if len(rows) > limit and page_rows:
        last = page_rows[-1]
        next_cursor = _encode_cursor("audit", scope, {"at": last["at"]}, int(last["id"]))
    return {"items": [audit_entry(row) for row in page_rows], "nextCursor": next_cursor}
