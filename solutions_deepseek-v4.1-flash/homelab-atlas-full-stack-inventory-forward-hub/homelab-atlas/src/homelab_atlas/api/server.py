"""Uvicorn entry point for the API seat."""

from __future__ import annotations

import uvicorn

from ..log import get_logger
from ..settings import Settings
from .app import create_app


def serve(settings: Settings) -> None:
    log = get_logger("api")
    app = create_app(settings)
    log.info("API listening on %s", settings.url)
    config = uvicorn.Config(
        app, host=settings.host, port=settings.port,
        log_level="info", access_log=False, lifespan="on",
    )
    uvicorn.Server(config).run()
