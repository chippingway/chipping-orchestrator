# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The connection scope one of a page's reads is issued inside.

The page's caches are not keyed on the connection: a key naming it would make every refreshed socket look like a
cache miss. Checking it out here and handing it to the read as its
`ReadConnection` is what keeps those keys connection-free while the reads still
share their thread's open socket.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from orchestrator.observability.analytics.query import connection_cache
from orchestrator.observability.analytics.query.requests import ReadConnection


def scoped_read[Answer](read: Callable[..., Answer], /, *read_args: Any, **options: Any) -> Answer:
    """Run `read(*read_args, connection=..., **options)` on this thread's analytics connection."""
    with connection_cache.analytics_connection() as conn:
        return read(*read_args, connection=ReadConnection(conn=conn), **options)
