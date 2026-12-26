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
own: the empty answer, the projection that reads its rows with the read's own
inputs bound into it, and whether it excludes its selection. Two answers are
decided here rather than in SQL. A selection the read marks excluded -- an
event filter leaving no finished run for a read that pins them, a cleared
multiselect on the issue trace, a non-positive row cap on either capped
listing -- returns the empty answer without dialing. A selection a read does
not mark reaches its projection, which decides for itself: the throughput and
recent-run projections return nothing for a cleared stage selection before
any SQL runs, while the summary, time-series, stage, and repository rollups
run a query whose predicate matches nothing. A database that is not
configured, with no caller-owned connection to fall back on, also returns the
empty answer, because "not wired up yet" is a page state and not a failure.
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
