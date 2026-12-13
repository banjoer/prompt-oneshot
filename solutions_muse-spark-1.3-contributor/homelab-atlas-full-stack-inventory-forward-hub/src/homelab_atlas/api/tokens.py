"""Device-token authentication for ingest routes. Only hashes are stored."""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

from fastapi import Request

from ..store.db import connect_readonly
from .problems import unauthenticated


@dataclass(frozen=True)
class TokenMeta:
    credential_id: str
    identifier: str
    collector_id: str | None
    device_id: str | None


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def require_device_token(request: Request) -> TokenMeta:
    supplied = request.headers.get("X-Device-Token")
    if not supplied:
        raise unauthenticated("An X-Device-Token header is required.")
    settings = request.app.state.settings
    conn = connect_readonly(settings.app_db)
    try:
        rows = conn.execute(
            "SELECT * FROM device_credentials WHERE kind='ingest_token'"
        ).fetchall()
        matched = None
        candidate = _digest(supplied)
        for row in rows:
            stored = row["secret_hash"] or ""
            if stored and hmac.compare_digest(stored, candidate):
                matched = row
                break
        if matched is None:
            raise unauthenticated("The device token is not valid.")
        collector = conn.execute(
            "SELECT * FROM collectors WHERE id=?", (matched["identifier"],)
        ).fetchone()
        collector_id = str(collector["id"]) if collector else None
        device_id = None
        if collector is not None and collector["kind"] == "agent":
            device_id = matched["device_id"]
        elif matched["identifier"].startswith("dev-"):
            device_id = matched["identifier"]
        return TokenMeta(
            credential_id=matched["id"],
            identifier=matched["identifier"],
            collector_id=collector_id,
            device_id=device_id,
        )
    finally:
        conn.close()
