# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The connection a public read runs on, and the skeleton every read shares.

A public read is a plain function of the `WindowFilters` it narrows by and one
`ReadConnection`, with any reader option -- a row cap, an ordering, an hour
offset -- as a typed keyword of its own. `ReadConnection` names which
connection that is: a caller-owned `conn`, else a fresh one opened with
`connect` (or the default factory) on `db_url` (or the configured URL). It is
never part of a cache key, because a live connection is not hashable.

`answer_read` is the part every read shares, so a read states only what is its
own: the empty answer, the projection that reads its rows, and whether its
selection can match anything. Two answers are decided here rather than in SQL.
A selection the read says no row can match -- an event filter excluding the
finished runs it pins, a cleared multiselect, a row cap of zero on a capped
listing -- returns the empty answer without dialing. So does a database that is not configured with no
caller-owned connection to fall back on, because "not wired up yet" is a page
state and not a failure.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from orchestrator.observability.analytics.query.execution import ReadQuery


@dataclass(frozen=True)
class ReadConnection:
    """Which connection one read runs on; every field left unset means the configured database."""

    db_url: str | None = None
    connect: Callable[[str], Any] | None = None
    conn: Any = None


# What a read runs on when its caller names no connection: a fresh one on the
# configured URL, closed once the rows are back.
CONFIGURED = ReadConnection()


def answer_read[Answer](
    connection: ReadConnection,
    empty: Answer,
    projection: Callable[..., Answer],
    *projection_args: Any,
    excluded: bool = False,
) -> Answer:
    """Return `projection(query, *projection_args)` on the resolved connection.

    Returns `empty` without dialing when `excluded` says no row can match or
    when neither a caller-owned connection nor a configured URL is available.
    """
    if excluded:
        return empty
    query = ReadQuery.resolve(connection.db_url, connection.connect, connection.conn)
    if not query.available:
        return empty
    return projection(query, *projection_args)
