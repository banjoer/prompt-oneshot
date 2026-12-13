"""FastAPI application factory."""

from __future__ import annotations

from fastapi import Depends, FastAPI, Request

from .. import __version__
from ..settings import Settings
from ..store import db
from ..store.migrations import ensure_jobs
from . import auth, commands, lab, problems, reads, spa


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(
        title="Homelab Atlas",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = settings
    app.state.version = __version__
    app.state.sessions = auth.SessionManager(settings)

    ensure_jobs(settings)

    problems.install(app)

    @app.get("/api/v1/health")
    def health():
        return {"status": "ok", "version": __version__}

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(
        reads.router, prefix="/api/v1", dependencies=[Depends(auth.require_session)]
    )
    app.include_router(commands.router, prefix="/api/v1")
    app.include_router(commands.ingest_router, prefix="/api/v1")
    app.include_router(lab.router, prefix="/api/v1", dependencies=[Depends(auth.require_session)])

    spa.install_spa(app, settings)
    return app
