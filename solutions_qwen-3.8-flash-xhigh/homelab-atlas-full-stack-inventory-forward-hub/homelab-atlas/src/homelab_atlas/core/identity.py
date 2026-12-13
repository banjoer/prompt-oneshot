"""Identity resolution helpers for ingest sightings."""

from __future__ import annotations

import re
from datetime import timedelta

from homelab_atlas.core.ids import new_ulid
from homelab_atlas.core.time import iso, parse_iso, utc_now_ms

_MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")
REVIEW_CONFIDENCE = 0.6
RECENT_IP_WINDOW = timedelta(hours=24)


def normalize_mac(value: str | None) -> str | None:
    if not value:
        return None
    text = value.strip().lower().replace("-", ":").replace(".", ":")
    if ":" not in text and len(text) == 12:
        text = ":".join(text[i : i + 2] for i in range(0, 12, 2))
    if not _MAC_RE.match(text):
        return None
    return text


def network_type_for_sources(sources: list[str] | None) -> str:
    source_set = {s.lower() for s in (sources or [])}
    if "shelly" in source_set:
        return "wifi"
    return "lan"


def confidence_for(row_confidence: float | None) -> float:
    return 1.0 if row_confidence is None else max(0.0, min(1.0, float(row_confidence)))


def notes_for_shelly(existing: str, shelly: dict | None) -> str:
    if not shelly:
        return existing
    parts = []
    gen = shelly.get("gen")
    model = shelly.get("model")
    fw = shelly.get("fw")
    if gen is not None:
        parts.append(f"Gen{gen}")
    if model:
        parts.append(str(model))
    if fw:
        parts.append(f"fw {fw}")
    text = " · ".join(parts)
    if not text:
        return existing
    if text in existing:
        return existing
    return f"{existing} · {text}".strip(" ·") if existing else text


def shelly_display_name(model: str | None) -> str:
    return f"Shelly · {model}" if model else "Shelly device"


def unknown_name(vendor: str | None, ip: str) -> str:
    vendor = (vendor or "").strip()
    return vendor if vendor else ip


def is_recent(last_seen: str | None, now, window: timedelta = RECENT_IP_WINDOW) -> bool:
    parsed = parse_iso(last_seen)
    if parsed is None:
        return False
    return (now - parsed) <= window


def new_id() -> str:
    return new_ulid()


def now_iso() -> str:
    return iso(utc_now_ms())
