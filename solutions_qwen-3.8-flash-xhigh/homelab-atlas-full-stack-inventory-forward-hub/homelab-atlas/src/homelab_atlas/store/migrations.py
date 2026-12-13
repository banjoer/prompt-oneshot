"""Sequential migration runner for app.db and jobs.db."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from homelab_atlas.core.time import iso_now

MIGRATIONS_ROOT = Path(__file__).resolve().parent.parent / "migrations"


def migration_files(kind: str) -> list[Path]:
    folder = MIGRATIONS_ROOT / kind
    if not folder.exists():
        return []
    return sorted(folder.glob("*.sql"))


def ensure_schema_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
    )


def applied_versions(conn: sqlite3.Connection) -> list[str]:
    ensure_schema_table(conn)
    rows = conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()
    return [row[0] for row in rows]


def apply_migrations(conn: sqlite3.Connection, kind: str) -> list[str]:
    ensure_schema_table(conn)
    done = set(applied_versions(conn))
    newly: list[str] = []
    for path in migration_files(kind):
        version = path.stem
        if version in done:
            continue
        sql = path.read_text(encoding="utf-8")
        conn.executescript(sql)
        conn.execute(
            "INSERT INTO schema_migrations(version, applied_at) VALUES(?, ?)",
            (version, iso_now()),
        )
        newly.append(version)
    return newly


def is_migrated(conn: sqlite3.Connection, kind: str) -> bool:
    try:
        versions = set(applied_versions(conn))
    except sqlite3.Error:
        return False
    required = {p.stem for p in migration_files(kind)}
    return bool(required) and required.issubset(versions)
