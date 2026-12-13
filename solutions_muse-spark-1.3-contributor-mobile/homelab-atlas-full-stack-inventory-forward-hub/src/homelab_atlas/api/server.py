"""Uvicorn server factory (used by the supervisor and available for embedding)."""

from __future__ import annotations

import uvicorn
from fastapi import FastAPI

from homelab_atlas.settings import Settings


def build_server(app: FastAPI, settings: Settings) -> uvicorn.Server:
    config = uvicorn.Config(
        app,
        host=settings.host,
        port=settings.port,
        log_level="warning",
        access_log=False,
        timeout_graceful_shutdown=5,
    )
    return uvicorn.Server(config)


def run_server(app: FastAPI, settings: Settings) -> None:
    build_server(app, settings).run()
