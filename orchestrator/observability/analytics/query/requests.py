# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The connection a public read runs on, and the skeleton every read shares.

Two answers are decided here rather than in SQL. A selection the read marks
excluded returns the empty answer without dialing. A database that is not
configured, with no caller-owned connection to fall back on, also returns the
empty answer, because "not wired up yet" is a page state and not a failure.
A selection past both reaches the read's projection, which decides for itself.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from orchestrator.observability.analytics.query.execution import ReadQuery


@dataclass(frozen=True)
class ReadConnection:
    """Which connection a read runs on (see `execution`); every field left unset means the configured database."""

    db_url: str | None = None
    connect: Callable[[str], Any] | None = None
    conn: Any = None


# What a read runs on when its caller names no connection.
CONFIGURED = ReadConnection()


def answer_read[Answer](
    connection: ReadConnection,
    empty: Answer,
    projection: Callable[[ReadQuery], Answer],
    *,
    excluded: bool = False,
) -> Answer:
    """Return `projection(query)` on the resolved connection.

    Returns `empty` without dialing when `excluded` says no row can match or
    when neither a caller-owned connection nor a configured URL is available.
    """
    if excluded:
        return empty
    query = ReadQuery.resolve(connection.db_url, connection.connect, connection.conn)
    if not query.available:
        return empty
    return projection(query)
