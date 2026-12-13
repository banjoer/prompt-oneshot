"""Serve the built SPA last, with history fallback and real JSON 404s."""

from __future__ import annotations

from pathlib import Path

from fastapi.responses import FileResponse

from homelab_atlas.api.problems import Problem
from homelab_atlas.settings import Settings


def spa_response(settings: Settings, full_path: str):
    dist = settings.resolve_web_dist()
    if full_path.startswith("api/"):
        raise Problem("not_found", f"no API route matches /{full_path}")
    clean = full_path.strip("/")
    if ".." in Path(clean).parts:
        raise Problem("not_found", "path not found")
    if clean:
        candidate = (dist / clean).resolve()
        try:
            candidate.relative_to(dist.resolve())
        except ValueError:
            raise Problem("not_found", "path not found")
        if candidate.is_file():
            return FileResponse(candidate)
    if clean.startswith("assets/") or (clean and "." in clean.rsplit("/", 1)[-1]):
        raise Problem("not_found", f"/{clean} does not exist")
    index = dist / "index.html"
    if not index.exists():
        raise Problem(
            "library_offline",
            "The SPA build is missing. Run `make web-build` before starting the server.",
        )
    return FileResponse(index)
