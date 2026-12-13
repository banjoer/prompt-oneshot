"""Request-scoped access to settings, connections and the token principal."""

from __future__ import annotations

import hashlib
import hmac
import sqlite3
from dataclasses import dataclass
from typing import Generator

from fastapi import Depends, Request

from homelab_atlas.settings import Settings
from homelab_atlas.store.db import connect_app, connect_jobs
from homelab_atlas.store.paths import Paths
from homelab_atlas.workers.seat import SeatRegistry

COOKIE_NAME = "atlas_session"


@dataclass(slots=True)
class ApiContext:
    settings: Settings
    paths: Paths
    registry: SeatRegistry
    auth: object


def get_context(request: Request) -> ApiContext:
    return request.app.state.ctx


def get_app_db(ctx: ApiContext = Depends(get_context)) -> Generator[sqlite3.Connection, None, None]:
    from homelab_atlas.store.db import LibraryOffline

    try:
        conn = connect_app(ctx.paths.app_db, readonly=True)
        try:
            conn.execute("SELECT version FROM schema_migrations LIMIT 1").fetchone()
        except sqlite3.Error as exc:
            conn.close()
            raise LibraryOffline(f"app.db is corrupt or has no schema: {exc}") from exc
    except LibraryOffline:
        raise
    try:
        yield conn
    finally:
        conn.close()


def get_jobs_db(ctx: ApiContext = Depends(get_context)) -> Generator[sqlite3.Connection, None, None]:
    conn = connect_jobs(ctx.paths.jobs_db)
    try:
        yield conn
    finally:
        conn.close()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def device_principal(
    request: Request,
    conn: sqlite3.Connection = Depends(get_app_db),
) -> dict:
    from homelab_atlas.api.problems import Problem

    token = request.headers.get("X-Device-Token")
    if not token:
        raise Problem(401, "unauthenticated", "X-Device-Token is required")
    computed = token_hash(token)
    rows = conn.execute(
        "SELECT dc.*, d.name AS device_name FROM device_credentials dc "
        "JOIN devices d ON d.id = dc.device_id WHERE dc.kind = 'ingest_token'"
    ).fetchall()
    matched = None
    for row in rows:
        stored = row["secret_hash"] or ""
        if hmac.compare_digest(stored, computed):
            matched = row
    if matched is None:
        raise Problem(401, "unauthenticated", "Invalid device token")
    return {
        "deviceId": matched["device_id"],
        "deviceName": matched["device_name"],
        "identifier": matched["identifier"],
        "credentialId": matched["id"],
    }
