"""Idempotent SQL migration runner for app.db and jobs.db."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from ..core.time import now_iso
from ..settings import Settings
from . import db
from .paths import harden_db_file

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


def _ensure_migrations_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
    )


def applied_versions(conn: sqlite3.Connection) -> set[str]:
    try:
        _ensure_migrations_table(conn)
        return {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    except sqlite3.DatabaseError:
        return set()


def apply_migrations(conn: sqlite3.Connection, kind: str) -> list[str]:
    directory = MIGRATIONS_DIR / kind
    if not directory.is_dir():
        raise RuntimeError(f"missing migrations directory {directory}")
    _ensure_migrations_table(conn)
    applied = applied_versions(conn)
    newly: list[str] = []
    for sql_file in sorted(directory.glob("*.sql")):
        version = sql_file.stem
        if version in applied:
            continue
        script = sql_file.read_text(encoding="utf-8")
        conn.executescript(script)
        conn.execute(
            "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
            (version, now_iso()),
        )
        conn.commit()
        newly.append(version)
    return newly


def migrate_app(settings: Settings) -> list[str]:
    settings.library_root.mkdir(parents=True, exist_ok=True)
    if settings.app_db.exists():
        conn = db.connect_app_write(settings.app_db)
        try:
            return apply_migrations(conn, "app")
        finally:
            conn.close()
    conn = sqlite3.connect(str(settings.app_db))
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        return apply_migrations(conn, "app")
    finally:
        conn.close()
        harden_db_file(settings.app_db)


def migrate_jobs(settings: Settings) -> list[str]:
    settings.library_root.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(settings.jobs_db))
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        return apply_migrations(conn, "jobs")
    finally:
        conn.close()
        harden_db_file(settings.jobs_db)


def ensure_jobs(settings: Settings, *, repair: bool = True) -> None:
    """jobs.db is disposable: recreate it when missing or corrupt."""
    try:
        conn = db.connect_jobs(settings.jobs_db)
        try:
            apply_migrations(conn, "jobs")
        finally:
            conn.close()
    except (sqlite3.DatabaseError, OSError):
        if not repair:
            raise
        for suffix in ("", "-wal", "-shm"):
            try:
                Path(str(settings.jobs_db) + suffix).unlink()
            except OSError:
                pass
        migrate_jobs(settings)
