"""SQLite connections.

app.db is opened read-only by the API and by the ingest seat. Only the
atlas-apply seat opens app.db for writing. jobs.db is the broker and is
written by the API (commands) and by workers (leases).
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

from .paths import LibraryOffline


def _configure(conn: sqlite3.Connection, *, readonly: bool) -> sqlite3.Connection:
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    if readonly:
        conn.execute("PRAGMA query_only = ON")
    else:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def _open(path: Path, *, readonly: bool, check_same_thread: bool = False) -> sqlite3.Connection:
    if not path.exists():
        raise LibraryOffline(f"database not found at {path}")
    uri = f"file:{quote(str(path))}?mode={'ro' if readonly else 'rwc'}"
    try:
        conn = sqlite3.connect(
            uri, uri=True, check_same_thread=check_same_thread, timeout=10.0
        )
        return _configure(conn, readonly=readonly)
    except sqlite3.DatabaseError as exc:
        raise LibraryOffline(f"cannot open {path.name}: {exc}") from exc


def connect_app_read(path: Path) -> sqlite3.Connection:
    return _open(path, readonly=True)


def connect_app_write(path: Path) -> sqlite3.Connection:
    return _open(path, readonly=False)


def connect_jobs(path: Path, *, readonly: bool = False) -> sqlite3.Connection:
    return _open(path, readonly=readonly)


@contextmanager
def app_read(path: Path):
    conn = connect_app_read(path)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def app_write(path: Path):
    conn = connect_app_write(path)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def jobs_conn(path: Path, *, readonly: bool = False):
    conn = connect_jobs(path, readonly=readonly)
    try:
        yield conn
    finally:
        conn.close()


def check_integrity(path: Path) -> str:
    conn = _open(path, readonly=True)
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
        return row[0] if row else "unknown"
    finally:
        conn.close()
