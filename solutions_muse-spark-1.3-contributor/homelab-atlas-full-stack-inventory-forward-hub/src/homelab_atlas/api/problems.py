"""RFC-7807 problem responses with stable application codes."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM_MEDIA_TYPE = "application/problem+json"
TITLES = {
    "unauthenticated": "Authentication required",
    "forbidden": "Forbidden",
    "field_invalid": "Field invalid",
    "not_found": "Not found",
    "conflict": "Conflict",
    "rate_limited": "Too many attempts",
    "library_offline": "Library offline",
    "invalid_cursor": "Invalid cursor",
    "internal_error": "Internal error",
}


class Problem(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        detail: str,
        *,
        title: str | None = None,
        instance: str | None = None,
        extra: dict[str, Any] | None = None,
    ):
        self.status = status
        self.code = code
        self.detail = detail
        self.title = title or TITLES.get(code, "Request failed")
        self.instance = instance
        self.extra = extra or {}
        super().__init__(detail)

    def body(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": f"https://homelab.atlas/problems/{self.code}",
            "title": self.title,
            "status": self.status,
            "code": self.code,
            "detail": self.detail,
        }
        if self.instance:
            payload["instance"] = self.instance
        payload.update(self.extra)
        return payload


def response(problem: Problem) -> JSONResponse:
    return JSONResponse(
        problem.body(),
        status_code=problem.status,
        media_type=PROBLEM_MEDIA_TYPE,
    )


def unauthenticated(detail: str = "A valid session cookie is required.", instance: str | None = None) -> Problem:
    return Problem(401, "unauthenticated", detail, instance=instance)


def require(condition: bool, status: int, code: str, detail: str) -> None:
    if not condition:
        raise Problem(status, code, detail)


def install(app: FastAPI) -> None:
    @app.exception_handler(Problem)
    async def _problem(_: Request, exc: Problem) -> JSONResponse:
        return response(exc)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = []
        for item in exc.errors():
            errors.append(
                {
                    "loc": [str(part) for part in item.get("loc", [])],
                    "msg": item.get("msg", "invalid value"),
                    "type": item.get("type", "value_error"),
                }
            )
        first = errors[0]["msg"] if errors else "One or more fields are invalid."
        return response(
            Problem(
                422,
                "field_invalid",
                str(first),
                extra={"errors": errors[:20]},
            )
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "not_found" if exc.status_code == 404 else (
            "forbidden" if exc.status_code == 403 else "internal_error"
        )
        return response(
            Problem(
                exc.status_code,
                code,
                str(exc.detail if exc.detail else TITLES.get(code, "Request failed")),
            )
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        return response(
            Problem(500, "internal_error", "An unexpected error occurred while handling the request.")
        )
