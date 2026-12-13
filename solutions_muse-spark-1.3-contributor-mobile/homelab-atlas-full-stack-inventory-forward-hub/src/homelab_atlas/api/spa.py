"""Serve the built SPA with history fallback, last in route order."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from homelab_atlas.api.problems import Problem


def mount_spa(app: FastAPI, web_dist: Path) -> None:
    web_dist = Path(web_dist)

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        rel = full_path.strip("/")
        if rel == "api" or rel.startswith("api/"):
            raise Problem(404, "not_found", f"No API route at /{rel}")
        target = (web_dist / rel).resolve() if rel else web_dist.resolve()
        root = web_dist.resolve()
        inside = target == root or root in target.parents
        if inside and rel and target.is_file():
            headers = {"Cache-Control": "public, max-age=31536000, immutable"}
            if target.suffix not in {".js", ".css", ".woff", ".woff2"}:
                headers = {"Cache-Control": "no-cache"}
            return FileResponse(target, headers=headers)
        if "." in Path(rel).name:
            raise Problem(404, "not_found", f"Static asset /{rel} was not found")
        index = root / "index.html"
        if not index.exists():
            raise Problem(
                500,
                "internal_error",
                "The SPA build is missing. Run `make web-build` and restart.",
            )
        return FileResponse(
            index,
            media_type="text/html",
            headers={"Cache-Control": "no-store"},
        )
