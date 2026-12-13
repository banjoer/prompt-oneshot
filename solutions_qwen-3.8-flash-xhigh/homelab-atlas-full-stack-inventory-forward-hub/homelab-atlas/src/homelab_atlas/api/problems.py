"""RFC 7807-style application/problem+json errors with stable codes."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

TITLES = {
    "unauthenticated": "Authentication required",
    "forbidden": "Forbidden",
    "field_invalid": "Invalid field",
    "not_found": "Not found",
    "conflict": "Conflict",
    "rate_limited": "Too many requests",
    "library_offline": "Library unavailable",
    "invalid_cursor": "Invalid cursor",
    "internal_error": "Internal error",
}

STATUS = {
    "unauthenticated": 401,
    "forbidden": 403,
    "field_invalid": 422,
    "not_found": 404,
    "conflict": 409,
    "rate_limited": 429,
    "library_offline": 503,
    "invalid_cursor": 422,
    "internal_error": 500,
}


class Problem(Exception):
    def __init__(self, code: str, detail: str, *, status: int | None = None, instance: str | None = None):
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status = status or STATUS.get(code, 400)
        self.instance = instance

    def body(self) -> dict:
        payload = {
            "type": f"https://homelab-atlas.local/problems/{self.code}",
            "title": TITLES.get(self.code, "Error"),
            "status": self.status,
            "code": self.code,
            "detail": self.detail,
        }
        if self.instance:
            payload["instance"] = self.instance
        return payload


def problem_response(problem: Problem, request: Request | None = None) -> JSONResponse:
    headers = {}
    if problem.code == "rate_limited":
        headers["Retry-After"] = "60"
    if problem.status == 401:
        headers["WWW-Authenticate"] = 'Session realm="homelab-atlas"'
    payload = problem.body()
    if problem.instance is None and request is not None:
        payload["instance"] = request.url.path
    return JSONResponse(
        payload,
        status_code=problem.status,
        media_type="application/problem+json",
        headers=headers or None,
    )
