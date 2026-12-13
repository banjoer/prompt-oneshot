"""Serve the built SPA last, with history fallback and honest 404s."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse

from ..settings import Settings
from .problems import problem_response


def install_spa(app: FastAPI, settings: Settings) -> None:
    dist = settings.web_dist

    @app.get("/assets/{asset_path:path}")
    def asset(asset_path: str, request: Request):
        base = (dist / "assets").resolve()
        candidate = (base / asset_path).resolve()
        try:
            candidate.relative_to(base)
        except ValueError:
            return problem_response(request, 404, "not_found", "asset not found")
        if not candidate.is_file():
            return problem_response(request, 404, "not_found", "asset not found")
        return FileResponse(
            candidate,
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @app.get("/{full_path:path}")
    def spa(full_path: str, request: Request):
        if full_path.startswith("api/") or full_path == "api":
            return problem_response(request, 404, "not_found", "API route not found")
        if full_path.startswith("assets/"):
            return problem_response(request, 404, "not_found", "asset not found")
        index = dist / "index.html"
        if not index.is_file():
            return problem_response(
                request, 503, "library_offline",
                f"SPA build not found at {dist}; run `make web-build`.",
            )
        return FileResponse(
            index,
            headers={"Cache-Control": "no-store"},
            media_type="text/html",
        )

    @app.api_route(
        "/{full_path:path}",
        methods=["POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
        include_in_schema=False,
    )
    def not_found(full_path: str, request: Request):
        return problem_response(request, 404, "not_found", "route not found")
