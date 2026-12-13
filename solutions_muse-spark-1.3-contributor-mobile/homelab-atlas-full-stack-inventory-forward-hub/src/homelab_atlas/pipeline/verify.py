"""Verification pipeline shared by commands and lab listener changes."""

from __future__ import annotations

import sqlite3

from homelab_atlas.store.repository import verify_forward


def verify(conn: sqlite3.Connection, forward_id: str, *, actor: str = "admin") -> dict:
    return verify_forward(conn, forward_id, actor=actor)
