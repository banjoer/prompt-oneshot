"""Uvicorn entry point. Binds loopback only."""

from __future__ import annotations

import os

import uvicorn

from homelab_atlas.api.app import create_app
from homelab_atlas.log import get_logger
from homelab_atlas.settings import Settings

log = get_logger("api.server")


def run_api(settings: Settings) -> None:
    container_mode = os.environ.get("HUB_CONTAINER") == "1"
    if settings.host == "0.0.0.0" and container_mode:
        bind_host = "0.0.0.0"
    elif settings.host in ("127.0.0.1", "localhost"):
        bind_host = "127.0.0.1"
    else:
        raise SystemExit(
            f"homelab-atlas refuses to bind {settings.host}: the only host listener is 127.0.0.1."
        )
    app = create_app(settings)
    uvicorn.run(
        app,
        host=bind_host,
        port=settings.port,
        log_level="warning",
        access_log=False,
    )
