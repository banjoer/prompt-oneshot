"""RFC 7807 problem responses."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from homelab_atlas.store.db import LibraryOffline


class Problem(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        detail: str,
        *,
        title: str | None = None,
        instance: str | None = None,
        headers: dict[str, str] | None = None,
        extra: dict | None = None,
    ):
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.title = title or DEFAULT_TITLES.get(code, "Request failed")
        self.instance = instance
        self.headers = headers or {}
        self.extra = extra or {}

    def body(self, path: str | None = None) -> dict:
        payload = {
            "type": f"https://homelab-atlas.local/problems/{self.code}",
            "title": self.title,
            "status": self.status,
            "code": self.code,
            "detail": self.detail,
        }
        if self.instance or path:
            payload["instance"] = self.instance or path
        payload.update(self.extra)
        return payload


DEFAULT_TITLES = {
    "unauthenticated": "Authentication required",
    "forbidden": "Forbidden",
    "field_invalid": "Validation failed",
    "not_found": "Not found",
    "conflict": "Conflict",
    "rate_limited": "Too many attempts",
    "library_offline": "Library offline",
    "invalid_cursor": "Invalid cursor",
    "internal_error": "Internal error",
}


def problem_response(problem: Problem, path: str | None = None) -> JSONResponse:
    return JSONResponse(
        problem.body(path),
        status_code=problem.status,
        media_type="application/problem+json",
        headers=problem.headers or None,
    )


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(Problem)
    async def _problem(request: Request, exc: Problem) -> JSONResponse:
        return problem_response(exc, request.url.path)

    @app.exception_handler(LibraryOffline)
    async def _library(request: Request, exc: LibraryOffline) -> JSONResponse:
        return problem_response(
            Problem(
                503,
                "library_offline",
                f"The library is unavailable: {exc}. Run `homelab-atlas migrate`.",
                title="Library offline",
            ),
            request.url.path,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = []
        for err in exc.errors():
            loc = ".".join(str(part) for part in err.get("loc", []) if part != "body")
            fields.append(f"{loc or 'body'}: {err.get('msg', 'invalid value')}")
        return problem_response(
            Problem(
                422,
                "field_invalid",
                "; ".join(fields) or "Request validation failed",
                title="Validation failed",
            ),
            request.url.path,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {
            401: "unauthenticated",
            403: "forbidden",
            404: "not_found",
            405: "field_invalid",
            409: "conflict",
            429: "rate_limited",
        }.get(exc.status_code, "internal_error")
        return problem_response(
            Problem(exc.status_code, code, str(exc.detail)), request.url.path
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        from homelab_atlas.log import error

        error("unhandled api error", path=request.url.path, error=f"{type(exc).__name__}: {exc}")
        return problem_response(
            Problem(500, "internal_error", "An unexpected error occurred."),
            request.url.path,
        )
