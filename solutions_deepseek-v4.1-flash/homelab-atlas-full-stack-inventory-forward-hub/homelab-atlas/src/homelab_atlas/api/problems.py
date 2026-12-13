"""RFC-7807-style problem responses."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..store.paths import LibraryOffline
from ..store.repository import Conflict, FieldInvalid, InvalidCursor, NotFound

CODES = {
    400: "field_invalid",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    409: "conflict",
    422: "field_invalid",
    429: "rate_limited",
    500: "internal_error",
    503: "library_offline",
}


class Problem(Exception):
    def __init__(self, status: int, code: str, detail: str, *,
                 title: str | None = None, extra: dict[str, Any] | None = None):
        self.status = status
        self.code = code
        self.detail = detail
        self.title = title or code.replace("_", " ").title()
        self.extra = extra or {}
        super().__init__(detail)


def problem_response(request: Request, status: int, code: str, detail: str,
                     title: str | None = None,
                     extra: dict[str, Any] | None = None) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"https://homelab-atlas.local/problems/{code}",
        "title": title or code.replace("_", " ").title(),
        "status": status,
        "code": code,
        "detail": detail,
        "instance": request.url.path,
    }
    if extra:
        body.update(extra)
    return JSONResponse(body, status_code=status, media_type="application/problem+json")


def install(app: FastAPI) -> None:
    @app.exception_handler(Problem)
    async def _problem(request: Request, exc: Problem):
        return problem_response(request, exc.status, exc.code, exc.detail,
                                exc.title, exc.extra)

    @app.exception_handler(InvalidCursor)
    async def _cursor(request: Request, exc: InvalidCursor):
        return problem_response(request, 422, "invalid_cursor", str(exc))

    @app.exception_handler(FieldInvalid)
    async def _field(request: Request, exc: FieldInvalid):
        return problem_response(request, 422, "field_invalid", str(exc))

    @app.exception_handler(Conflict)
    async def _conflict(request: Request, exc: Conflict):
        return problem_response(request, 409, "conflict", str(exc))

    @app.exception_handler(NotFound)
    async def _not_found(request: Request, exc: NotFound):
        return problem_response(request, 404, "not_found", f"{exc} not found")

    @app.exception_handler(LibraryOffline)
    async def _offline(request: Request, exc: LibraryOffline):
        return problem_response(
            request, 503, "library_offline",
            f"library is offline: {exc}. Run `homelab-atlas migrate` or restore app.db.",
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        errors = []
        for item in exc.errors():
            loc = ".".join(str(p) for p in item.get("loc", []) if p != "body")
            errors.append({"field": loc or "body", "message": item.get("msg", "invalid")})
        return problem_response(
            request, 422, "field_invalid", "request body or query is invalid",
            extra={"errors": errors},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        code = CODES.get(exc.status_code, "not_found" if exc.status_code == 404 else "internal_error")
        detail = exc.detail if isinstance(exc.detail, str) else "request failed"
        return problem_response(request, exc.status_code, code, detail)

    @app.exception_handler(Exception)
    async def _internal(request: Request, exc: Exception):
        return problem_response(request, 500, "internal_error", "internal server error")
