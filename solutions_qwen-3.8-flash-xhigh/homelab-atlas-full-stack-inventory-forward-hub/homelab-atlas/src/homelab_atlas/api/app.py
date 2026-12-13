"""FastAPI application: API under /api/v1, SPA mounted last."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from homelab_atlas import PRODUCED_AT, PRODUCED_BY, __version__
from homelab_atlas.api import commands, lab, reads
from homelab_atlas.api import auth as auth_module
from homelab_atlas.api.auth import AuthManager
from homelab_atlas.api.problems import Problem, problem_response
from homelab_atlas.api.spa import spa_response
from homelab_atlas.log import get_logger
from homelab_atlas.settings import Settings

log = get_logger("api")


def create_app(settings: Settings) -> FastAPI:
    if not settings.admin_password:
        raise RuntimeError("HUB_ADMIN_PASSWORD is required to start the API")
    if not settings.session_secret:
        raise RuntimeError("HUB_SESSION_SECRET is required to start the API")

    app = FastAPI(
        title="Homelab Atlas",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = settings
    app.state.auth = AuthManager(settings.admin_password, settings.session_secret)

    api = APIRouter(prefix="/api/v1")
    api.include_router(auth_module.router)
    api.include_router(reads.router)
    api.include_router(commands.router)
    api.include_router(lab.router)
    app.include_router(api)

    @app.exception_handler(Problem)
    def _problem_handler(request: Request, exc: Problem):
        return problem_response(exc, request)

    @app.exception_handler(RequestValidationError)
    def _validation_handler(request: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(part) for part in first.get("loc", []) if part != "body")
        message = first.get("msg", "invalid request")
        detail = f"{loc}: {message}" if loc else message
        return problem_response(Problem("field_invalid", detail), request)

    @app.exception_handler(StarletteHTTPException)
    def _http_handler(request: Request, exc: StarletteHTTPException):
        if exc.status_code == 404:
            return problem_response(Problem("not_found", "No route matches this URL."), request)
        return problem_response(
            Problem(
                "field_invalid" if exc.status_code < 500 else "internal_error",
                str(exc.detail),
                status=exc.status_code,
            ),
            request,
        )

    @app.exception_handler(sqlite3.DatabaseError)
    def _database_handler(request: Request, exc: sqlite3.DatabaseError):
        return problem_response(
            Problem("library_offline", f"SQLite error: {exc}"), request
        )

    @app.exception_handler(Exception)
    def _unhandled(request: Request, exc: Exception):
        log.exception("unhandled API error on %s", request.url.path)
        return problem_response(
            Problem("internal_error", "An unexpected error occurred."), request
        )

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str, request: Request):
        return spa_response(settings, full_path)

    @app.api_route(
        "/{full_path:path}",
        methods=["POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
        include_in_schema=False,
    )
    def spa_fallback_other(full_path: str, request: Request):
        raise Problem("not_found", f"No route matches /{full_path}.")

    return app


def build_info() -> dict:
    return {"producedAt": PRODUCED_AT, "producedBy": PRODUCED_BY, "version": __version__}
