"""Request-scoped dependencies: DB connections and session/CSRF checks."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager

from fastapi import Request

from homelab_atlas.api.auth import Session
from homelab_atlas.api.problems import Problem
from homelab_atlas.settings import Settings
from homelab_atlas.store.db import (
    DatabaseUnavailable,
    connect_app_ro,
    connect_jobs,
)


def settings_of(request: Request) -> Settings:
    return request.app.state.settings


def auth_of(request: Request):
    return request.app.state.auth


@contextmanager
def read_app(request: Request):
    settings = settings_of(request)
    try:
        conn = connect_app_ro(settings.app_db)
    except DatabaseUnavailable as exc:
        raise Problem("library_offline", f"app.db is unavailable: {exc}") from exc
    try:
        yield conn
    except sqlite3.DatabaseError as exc:
        raise Problem("library_offline", f"app.db read failed: {exc}") from exc
    finally:
        conn.close()


@contextmanager
def jobs_db(request: Request):
    settings = settings_of(request)
    try:
        conn = connect_jobs(settings.jobs_db)
    except DatabaseUnavailable as exc:
        raise Problem("library_offline", f"jobs.db is unavailable: {exc}") from exc
    try:
        yield conn
    except sqlite3.DatabaseError as exc:
        raise Problem("library_offline", f"jobs.db failed: {exc}") from exc
    finally:
        conn.close()


def session(request: Request) -> Session:
    return auth_of(request).require_session(request)


def csrf_session(request: Request) -> Session:
    sess = auth_of(request).require_session(request)
    auth_of(request).require_csrf(request, sess)
    return sess
