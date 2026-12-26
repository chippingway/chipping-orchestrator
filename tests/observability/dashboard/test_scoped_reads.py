# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The connection a page's read runs on, and how it reaches that read.

Every case here replaces the connection owner's scope, because what this owner
decides is only that a read is issued inside one and handed what it yielded --
what that scope opens, caches, and evicts is settled a package away.
"""

from __future__ import annotations

import unittest
from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial
from typing import Any
from unittest.mock import patch

from orchestrator.observability.analytics.query import connection_cache
from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.analytics.query.requests import ReadConnection
from orchestrator.observability.dashboard import scoped_reads

_CONNECTION = "socket"

_ENTERED = "entered"

_READ = "read"

_EXITED = "exited"

# What one read looks like from outside: opened, issued, closed, in that order.
_ONE_SCOPED_READ = (_ENTERED, _READ, _EXITED)

_ROWS = ("row",)

_ISSUE = 42

_FILTERS = WindowFilters(repo="owner/repo", issue=_ISSUE)

_LIMIT = 100

_SCOPE_ATTRIBUTE = "analytics_connection"

# One read as it was issued: its positional arguments, then its keywords.
_Call = tuple[tuple, dict[str, Any]]


@contextmanager
def _recording_scope(conn: Any, events: list[str]) -> Iterator[Any]:
    """A stand-in scope that reports when it is entered and left."""
    events.append(_ENTERED)
    try:
        yield conn
    finally:
        events.append(_EXITED)


def _record_read(
    calls: list[_Call],
    *read_args: Any,
    **keywords: Any,
) -> tuple[str, ...]:
    calls.append((read_args, keywords))
    return _ROWS


def _record_scoped_read(events: list[str], **keywords: Any) -> None:
    events.append(_READ)


class ScopedReadTest(unittest.TestCase):
    """One read, one checkout of this thread's analytics connection."""

    def test_the_read_is_handed_the_scoped_connection(self) -> None:
        # The connection reaches the read as its connection record and the
        # filters and options travel beside it untouched: a cached wrapper
        # hashes only what it was narrowed by, so the socket has to be added
        # here rather than carried in by the caller.
        calls: list[_Call] = []

        read_rows = self._scoped_read(
            _CONNECTION,
            partial(_record_read, calls),
            _FILTERS,
            limit=_LIMIT,
        )

        self.assertEqual(read_rows, _ROWS)
        self.assertEqual(
            calls,
            [((_FILTERS,), {"connection": ReadConnection(conn=_CONNECTION), "limit": _LIMIT})],
        )

    def test_each_read_runs_inside_its_own_scope(self) -> None:
        # The scope is what the connection owner evicts a broken socket on, so
        # a read that returned outside it would leave the next caller on this
        # thread holding a descriptor nobody checked.
        events: list[str] = []
        read = partial(_record_scoped_read, events)

        with patch.object(
            connection_cache,
            _SCOPE_ATTRIBUTE,
            partial(_recording_scope, _CONNECTION, events),
        ):
            scoped_reads.scoped_read(read)
            scoped_reads.scoped_read(read)

        self.assertEqual(tuple(events), _ONE_SCOPED_READ + _ONE_SCOPED_READ)

    def test_no_database_still_reaches_the_read(self) -> None:
        # The scope yields `None` when no database is configured, and every
        # read short-circuits on it into an empty result. Skipping the call
        # here instead would hand the page nothing to render its "no data"
        # state from.
        calls: list[_Call] = []

        self._scoped_read(None, partial(_record_read, calls))

        self.assertEqual(calls, [((), {"connection": ReadConnection(conn=None)})])

    def _scoped_read(self, conn: Any, read: Any, *read_args: Any, **options: Any) -> Any:
        """Run `read` against a scope yielding `conn`."""
        with patch.object(
            connection_cache,
            _SCOPE_ATTRIBUTE,
            partial(_recording_scope, conn, []),
        ):
            return scoped_reads.scoped_read(read, *read_args, **options)


if __name__ == "__main__":
    unittest.main()
