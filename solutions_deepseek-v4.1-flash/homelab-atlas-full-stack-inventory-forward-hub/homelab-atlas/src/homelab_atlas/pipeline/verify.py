"""Forward verification helper shared by commands and reads."""

from __future__ import annotations

from ..store import repository


def verify(conn, forward_id: str) -> dict:
    return repository.verify_forward(conn, forward_id)


def status_for(conn, forward_id: str) -> str:
    data = repository.get_forward(conn, forward_id)
    return data["forward"]["status"]
