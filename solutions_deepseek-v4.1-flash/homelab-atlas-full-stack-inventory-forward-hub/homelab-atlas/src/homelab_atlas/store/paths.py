"""Filesystem layout for a library root."""

from __future__ import annotations

import os
from pathlib import Path

from ..settings import Settings


class LibraryOffline(RuntimeError):
    """Raised when the app database is missing, unreadable or corrupt."""


def ensure_root(settings: Settings) -> Path:
    root = settings.library_root
    root.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(root, 0o700)
    except OSError:
        pass
    return root


def harden_db_file(path: Path) -> None:
    if path.exists():
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
