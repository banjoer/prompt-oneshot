"""Migration runner for ``app.db`` and ``jobs.db``."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from homelab_atlas.core.time import iso_now
from homelab_atlas.store.db import LibraryOffline, connect_app, connect_jobs
from homelab_atlas.store.paths import Paths

MIGRATIONS_ROOT = Path(__file__).resolve().parent.parent / "migrations"


def _migration_files(kind: str) -> list[Path]:
    folder = MIGRATIONS_ROOT / kind
    if not folder.exists():
        return []
    return sorted(folder.glob("*.sql"))


def _apply(conn: sqlite3.Connection, kind: str) -> list[str]:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    applied = {
        row[0]
        for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
    }
    newly: list[str] = []
    for file in _migration_files(kind):
        version = file.stem
        if version in applied:
            continue
        sql = file.read_text(encoding="utf-8")
        try:
            conn.executescript(sql)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (version, iso_now()),
            )
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            raise LibraryOffline(f"migration {kind}/{version} failed: {exc}") from exc
        newly.append(version)
    return newly


def migrate_app(paths: Paths) -> list[str]:
    paths.ensure()
    conn = connect_app(paths.app_db, readonly=False)
    try:
        return _apply(conn, "app")
    finally:
        conn.close()


def migrate_jobs(paths: Paths) -> list[str]:
    paths.ensure()
    conn = connect_jobs(paths.jobs_db)
    try:
        return _apply(conn, "jobs")
    finally:
        conn.close()


def migrate_all(paths: Paths) -> dict[str, list[str]]:
    return {"app": migrate_app(paths), "jobs": migrate_jobs(paths)}


def applied_versions(paths: Paths) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {"app": [], "jobs": []}
    for kind, path in (("app", paths.app_db), ("jobs", paths.jobs_db)):
        if not path.exists():
            continue
        try:
            conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5.0)
            try:
                rows = conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()
                result[kind] = [r[0] for r in rows]
            finally:
                conn.close()
        except sqlite3.Error:
            continue
    return result
