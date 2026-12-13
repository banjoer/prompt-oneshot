"""SQLite connection helpers.

app.db is only ever written by the atlas-apply seat (and the documented
offline CLI exceptions migrate / seed / reset). The API opens app.db
read-only. jobs.db is the durable broker shared by the API and the seats.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from homelab_atlas.store.paths import harden_db_file


class DatabaseUnavailable(RuntimeError):
    """Raised when a SQLite file cannot be opened or is corrupt."""


def _configure(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")


def connect_app_ro(path: Path) -> sqlite3.Connection:
    if not path.exists():
        raise DatabaseUnavailable(f"app database is missing at {path}")
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10.0)
        _configure(conn)
        conn.execute("PRAGMA query_only = ON")
        conn.execute("SELECT 1 FROM schema_migrations LIMIT 1").fetchone()
        return conn
    except sqlite3.Error as exc:
        raise DatabaseUnavailable(str(exc)) from exc


def connect_app_rw(path: Path) -> sqlite3.Connection:
    try:
        conn = sqlite3.connect(path, timeout=30.0, isolation_level=None, check_same_thread=False)
        _configure(conn)
        conn.execute("PRAGMA journal_mode = WAL")
        harden_db_file(path)
        return conn
    except sqlite3.Error as exc:
        raise DatabaseUnavailable(str(exc)) from exc


def connect_jobs(path: Path, *, create: bool = True) -> sqlite3.Connection:
    if not create and not path.exists():
        raise DatabaseUnavailable(f"jobs database is missing at {path}")
    try:
        conn = sqlite3.connect(path, timeout=30.0, isolation_level=None, check_same_thread=False)
        _configure(conn)
        conn.execute("PRAGMA journal_mode = WAL")
        return conn
    except sqlite3.Error as exc:
        raise DatabaseUnavailable(str(exc)) from exc


def transaction(conn: sqlite3.Connection):
    """Explicit IMMEDIATE transaction context manager for a write connection."""

    class _Tx:
        def __enter__(self):
            conn.execute("BEGIN IMMEDIATE")
            return conn

        def __exit__(self, exc_type, exc, tb):
            if exc_type is None:
                conn.execute("COMMIT")
            else:
                conn.execute("ROLLBACK")
            return False

    return _Tx()


def open_read_app(path: Path):
    """Context manager yielding a read-only app connection, always closed."""

    class _Ctx:
        def __enter__(self):
            self.conn = connect_app_ro(path)
            return self.conn

        def __exit__(self, exc_type, exc, tb):
            self.conn.close()
            return False

    return _Ctx()
