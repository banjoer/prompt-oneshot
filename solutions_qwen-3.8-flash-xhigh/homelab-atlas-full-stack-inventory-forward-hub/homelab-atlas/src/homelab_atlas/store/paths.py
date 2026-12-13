"""Library layout: everything lives under one library root."""

from __future__ import annotations

import os
from pathlib import Path

from homelab_atlas.settings import Settings

APP_DB = "app.db"
JOBS_DB = "jobs.db"
LOCK = ".lock"


def ensure_root(settings: Settings) -> Path:
    root = settings.library_root
    root.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(root, 0o700)
    except OSError:
        pass
    return root


def app_db_path(settings: Settings) -> Path:
    return settings.library_root / APP_DB


def jobs_db_path(settings: Settings) -> Path:
    return settings.library_root / JOBS_DB


def lock_path(settings: Settings) -> Path:
    return settings.library_root / LOCK


def harden_db_file(path: Path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
