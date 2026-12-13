# Homelab Atlas — full-stack inventory, presence & SSH forward hub.
# Produced 2026-12-13 21:15 UTC by DeepSeek V4.1 Flash 1017.
"""Homelab Atlas.

A local-first inventory and SSH forward hub. The API is a read-only reader of
``app.db``; every application write happens in the ``atlas-apply`` seat, which
is coordinated through the durable broker in ``jobs.db``.
"""

__version__ = "0.1.0"
__produced_at__ = "2026-12-13T21:15:00Z"
__author__ = "DeepSeek V4.1 Flash 1017"
