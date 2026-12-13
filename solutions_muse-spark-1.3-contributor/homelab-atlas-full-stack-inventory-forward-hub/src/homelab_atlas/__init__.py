# Homelab Atlas — local-first homelab inventory, presence & SSH forward hub.
# Produced: 2026-12-13T21:24:40Z (2026-12-13 22:24:40 CET)
# Author / model: DeepSeek V4.1 Flash 1017
"""Homelab Atlas.

A single-origin FastAPI + SQLite + React application. The API is a read-only
consumer of ``app.db``; the ``atlas-apply`` seat is the only writer. Commands
travel through a durable SQLite broker in ``jobs.db``.
"""

__version__ = "1.0.0"
__produced_at__ = "2026-12-13T21:24:40Z"
__author_identity__ = "DeepSeek V4.1 Flash 1017"
