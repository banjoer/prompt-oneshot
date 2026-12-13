"""Uvicorn server factory."""

from __future__ import annotations

from ..settings import Settings
from .app import create_app


def build(settings: Settings, supervisor=None):
    application = create_app(settings, supervisor)
    return application
