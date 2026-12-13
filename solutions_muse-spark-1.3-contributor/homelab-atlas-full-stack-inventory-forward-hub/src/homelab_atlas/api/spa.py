"""SPA static mounting with history fallback; assets stay real 404s."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.staticfiles import StaticFiles

from ..settings import Settings


class SPAStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope):  # type: ignore[override]
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404:
                raise
            lowered = path.lower()
            if lowered.startswith("api/") or lowered.startswith("assets/"):
                raise
            if "." in Path(lowered).name:
                raise
            return await super().get_response("index.html", scope)


def mount(app: FastAPI, settings: Settings) -> bool:
    index = settings.web_dist / "index.html"
    if not index.exists():
        return False
    app.mount(
        "/",
        SPAStaticFiles(directory=str(settings.web_dist), html=True),
        name="spa",
    )
    return True
