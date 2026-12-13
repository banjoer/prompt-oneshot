"""FastAPI application factory."""

from __future__ import annotations

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from homelab_atlas import __version__
from homelab_atlas.api import auth, commands, lab, problems, reads
from homelab_atlas.api.deps import ApiContext, device_principal, get_jobs_db
from homelab_atlas.api.schemas import AgentPayload, ScanPayload
from homelab_atlas.api.spa import mount_spa
from homelab_atlas.broker.topology import ROUTING_AGENT, ROUTING_SCAN
from homelab_atlas.settings import Settings
from homelab_atlas.store.paths import Paths
from homelab_atlas.workers.seat import SeatRegistry


def create_app(settings: Settings, paths: Paths, registry: SeatRegistry) -> FastAPI:
    if not settings.admin_password or not settings.session_secret:
        raise RuntimeError("HUB_ADMIN_PASSWORD and HUB_SESSION_SECRET are required")
    manager = auth.AuthManager(
        password=settings.admin_password,
        secret=settings.session_secret,
        user=settings.admin_user,
    )
    app = FastAPI(
        title="Homelab Atlas",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.ctx = ApiContext(settings=settings, paths=paths, registry=registry, auth=manager)

    problems.install_handlers(app)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/v1/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    app.include_router(auth.router)
    app.include_router(reads.router)
    app.include_router(commands.router)
    app.include_router(lab.router)

    @app.post("/api/v1/ingest/scan", status_code=202)
    def ingest_scan(
        body: ScanPayload,
        principal: dict = Depends(device_principal),
        jobs=Depends(get_jobs_db),
    ) -> JSONResponse:
        payload = body.model_dump()
        payload["collectorId"] = principal["identifier"]
        command_id = commands.enqueue(
            jobs,
            kind="ingest.scan",
            endpoint="POST /api/v1/ingest/scan",
            request_body=payload,
            routing_key=ROUTING_SCAN,
        )
        return JSONResponse({"commandId": command_id}, status_code=202)

    @app.post("/api/v1/ingest/agent", status_code=202)
    def ingest_agent(
        body: AgentPayload,
        principal: dict = Depends(device_principal),
        jobs=Depends(get_jobs_db),
    ) -> JSONResponse:
        payload = body.model_dump()
        payload["deviceId"] = principal["deviceId"]
        payload["collectorId"] = principal["identifier"]
        command_id = commands.enqueue(
            jobs,
            kind="ingest.agent",
            endpoint="POST /api/v1/ingest/agent",
            request_body=payload,
            routing_key=ROUTING_AGENT,
        )
        return JSONResponse({"commandId": command_id}, status_code=202)

    @app.api_route(
        "/api/{rest:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
        include_in_schema=False,
    )
    def api_not_found(rest: str):
        raise problems.Problem(404, "not_found", f"No API route at /api/{rest}")

    mount_spa(app, settings.web_dist)
    return app
