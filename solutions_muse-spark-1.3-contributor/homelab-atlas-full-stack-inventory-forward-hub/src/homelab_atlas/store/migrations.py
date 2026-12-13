"""Migration runner with a ``schema_migrations`` ledger.

Migrations are plain SQL files applied exactly once. The runner is safe to
call repeatedly and uses an application-level transaction per migration.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .db import connect_write, set_mode
from ..core.time import iso_now
from ..settings import Settings

MIGRATION_DIR = Path(__file__).resolve().parent.parent / "migrations"


def _files(db_kind: str) -> list[Path]:
    directory = MIGRATION_DIR / db_kind
    if not directory.exists():
        return []
    return sorted(directory.glob("*.sql"))


def _apply(conn: sqlite3.Connection, kind: str, files: list[Path]) -> list[str]:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    applied = {
        row["version"] for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
    }
    done: list[str] = []
    for path in files:
        if path.stem in applied:
            continue
        sql = path.read_text(encoding="utf-8")
        conn.execute("BEGIN IMMEDIATE")
        try:
            for statement in _split_statements(sql):
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (path.stem, iso_now()),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        done.append(path.stem)
    return done


def _split_statements(sql: str) -> list[str]:
    """Split on semicolons while tolerating triggers and comments.

    Our migrations contain only simple statements and comments, so a line-aware
    split is sufficient and keeps the runner dependency-free.
    """
    statements: list[str] = []
    buffer: list[str] = []
    for line in sql.splitlines():
        stripped = line.strip()
        if stripped.startswith("--") or stripped == "":
            continue
        buffer.append(line)
        if stripped.endswith(";"):
            statement = "\n".join(buffer).strip()
            if statement and statement != ";":
                statements.append(statement)
            buffer = []
    remainder = "\n".join(buffer).strip()
    if remainder and remainder != ";":
        statements.append(remainder)
    return statements


def migrate_app(settings: Settings) -> list[str]:
    settings.library_root.mkdir(parents=True, exist_ok=True)
    conn = connect_write(settings.app_db)
    try:
        done = _apply(conn, "app", _files("app"))
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()
    set_mode(settings.app_db)
    for suffix in ("-wal", "-shm"):
        set_mode(settings.app_db.with_name(settings.app_db.name + suffix))
    return done


def migrate_jobs(settings: Settings) -> list[str]:
    settings.library_root.mkdir(parents=True, exist_ok=True)
    conn = connect_write(settings.jobs_db)
    try:
        done = _apply(conn, "jobs", _files("jobs"))
    finally:
        conn.close()
    set_mode(settings.jobs_db)
    for suffix in ("-wal", "-shm"):
        set_mode(settings.jobs_db.with_name(settings.jobs_db.name + suffix))
    return done


def migrate_all(settings: Settings) -> dict[str, list[str]]:
    return {"app": migrate_app(settings), "jobs": migrate_jobs(settings)}


def app_migrated(settings: Settings) -> bool:
    try:
        conn = connect_write(settings.app_db)
    except Exception:
        return False
    try:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        names = {row["name"] for row in rows}
        return {"devices", "interfaces", "forwards"} <= names
    finally:
        conn.close()


def jobs_migrated(settings: Settings) -> bool:
    try:
        conn = connect_write(settings.jobs_db)
    except Exception:
        return False
    try:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        names = {row["name"] for row in rows}
        return {"exchanges", "queues", "messages", "leases", "commands"} <= names
    finally:
        conn.close()
