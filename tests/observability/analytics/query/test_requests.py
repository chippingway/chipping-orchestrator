# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The skeleton every public read shares, and the call form each one takes."""
from __future__ import annotations

import inspect
import unittest
from typing import Any

from orchestrator.observability.analytics.query import (
    breakdown_reads,
    raw_reads,
    requests as _support,
    rollup_reads,
    skill_reads,
    usefulness_reads,
)
from orchestrator.observability.analytics.query.execution import ReadQuery
from tests.observability.analytics.query.query_fake_driver import (
    FakeConnect,
    FakeConnection,
)
from tests.observability.analytics.query.query_test_support import DB_URL, configured_db_url

_ROWS = ("row",)

_EMPTY = "empty"

_ARGUMENT = "argument"

_READ_MODULES = (breakdown_reads, raw_reads, rollup_reads, skill_reads, usefulness_reads)

# The two reads that describe the whole database rather than a selection of it.
_SOURCE_READS = frozenset(("get_filter_options", "get_data_extent"))

_MAX_ARGUMENTS = 5

# How many public reads the five read modules declare.
_READ_COUNT = 22


def _project(query: ReadQuery, argument: str) -> tuple[ReadQuery, str]:
    return query, argument


def _public_reads() -> list[Any]:
    return [
        read
        for module in _READ_MODULES
        for name, read in inspect.getmembers(module, inspect.isfunction)
        if name.startswith("get_") and inspect.getmodule(read) is module
    ]


def _positional(read: Any) -> list[str]:
    return [
        name
        for name, parameter in inspect.signature(read).parameters.items()
        if parameter.kind is not inspect.Parameter.KEYWORD_ONLY
    ]


class AnswerReadTest(unittest.TestCase):
    """What the skeleton does before and around the read's own projection."""

    def test_the_projection_runs_on_that_connection(self) -> None:
        # Every field of the connection record reaches the query the
        # projection runs on, and the read's own arguments follow it.
        conn = FakeConnection()
        connect = FakeConnect()
        query, argument = _support.answer_read(
            _support.ReadConnection(db_url=DB_URL, connect=connect, conn=conn),
            _EMPTY,
            _project,
            _ARGUMENT,
        )
        self.assertEqual((query.db_url, query.conn, argument), (DB_URL, conn, _ARGUMENT))
        self.assertIs(query.connect_fn, connect)

    def test_an_omitted_url_is_the_configured_one(self) -> None:
        with configured_db_url():
            query, _ = _support.answer_read(_support.CONFIGURED, _EMPTY, _project, _ARGUMENT)
        self.assertEqual(query.db_url, DB_URL)

    def test_no_match_or_no_database_never_dials(self) -> None:
        # A selection no row can match and a database nobody configured are
        # both settled before a connection is opened: the factory below
        # raises if it is ever called.
        connection = FakeConnect().as_read_connection
        for configured, excluded in ((DB_URL, True), (None, False)):
            with self.subTest(configured=configured, excluded=excluded), configured_db_url(configured):
                self.assertEqual(
                    _support.answer_read(connection, _EMPTY, _project, _ARGUMENT, excluded=excluded),
                    _EMPTY,
                )

    def test_an_owned_connection_needs_no_url(self) -> None:
        conn = FakeConnection(rows=(_ROWS,))
        with configured_db_url(None):
            rows = _support.answer_read(
                _support.ReadConnection(conn=conn),
                [],
                lambda query: query.select("SELECT 1"),
            )
        self.assertEqual(rows, [_ROWS])
        self.assertEqual(conn.close_called, 0)


class CallFormTest(unittest.TestCase):
    """Every public read takes its filters and one connection record, typed."""

    def test_filters_then_a_keyword_connection(self) -> None:
        # The two whole-database reads take no filters at all; every other read
        # takes its filter record first, and a connection record and its own
        # options as keywords.
        reads = _public_reads()
        self.assertEqual(len(reads), _READ_COUNT)
        for read in reads:
            with self.subTest(read=read.__name__):
                signature = inspect.signature(read)
                connection = signature.parameters["connection"]
                self.assertLessEqual(len(signature.parameters), _MAX_ARGUMENTS)
                self.assertEqual(
                    (connection.kind, connection.default),
                    (inspect.Parameter.KEYWORD_ONLY, _support.CONFIGURED),
                )
                expected = [] if read.__name__ in _SOURCE_READS else ["filters"]
                self.assertEqual(_positional(read), expected)


if __name__ == "__main__":
    unittest.main()
