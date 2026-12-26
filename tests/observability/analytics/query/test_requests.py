# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The skeleton every public read shares, and the call form each one takes."""
from __future__ import annotations

import inspect
import unittest
from types import MappingProxyType
from typing import Any

from orchestrator.observability.analytics.query import (
    breakdown_reads,
    raw_reads,
    requests as _support,
    rollup_reads,
    skill_adoption,
    skill_matrices,
    skill_reads,
    usefulness_reads,
)
from orchestrator.observability.analytics.query.execution import ReadQuery
from orchestrator.observability.analytics.query.filters import UNFILTERED, WindowFilters
from tests.observability.analytics.query.query_fake_driver import (
    FakeConnect,
    FakeConnection,
)
from tests.observability.analytics.query.query_test_support import DB_URL, configured_db_url

_ROWS = ("row",)

_EMPTY = "empty"

_READ_MODULES = (breakdown_reads, raw_reads, rollup_reads, skill_reads, usefulness_reads)

# The two reads that describe the whole database rather than a selection of it.
_SOURCE_READS = frozenset(("get_filter_options", "get_data_extent"))

_MAX_ARGUMENTS = 5

# How many public reads the five read modules declare.
_READ_COUNT = 22

# The one read whose filters a caller must name: a trace needs its issue.
_REQUIRED_FILTERS = "get_issue_events"

_RECENT_RUN_LIMIT = 50

_ISSUE_LIMIT = 100

_LIMIT = "limit"

# Each read's options beyond its filters and connection: the type each is
# annotated in and the value an omitted one takes. A read not listed has none.
_OPTIONS = MappingProxyType({
    "get_recent_agent_exits": {_LIMIT: (int, _RECENT_RUN_LIMIT)},
    "get_issues": {_LIMIT: (int, _ISSUE_LIMIT), "sort_by": (str, "last_seen")},
    "get_hourly_heatmap": {"tz_offset_hours": (int, 0)},
    "get_skill_trigger_matrix": {_LIMIT: (int, skill_matrices.SKILL_MATRIX_ROW_LIMIT)},
    "get_skill_adoption": {_LIMIT: (int, skill_adoption.SKILL_ADOPTION_ROW_LIMIT)},
})

_READ_PARAMETERS = frozenset(("filters", "connection"))


def _project(query: ReadQuery) -> ReadQuery:
    return query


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
        # projection runs on.
        conn = FakeConnection()
        connect = FakeConnect()
        query = _support.answer_read(
            _support.ReadConnection(db_url=DB_URL, connect=connect, conn=conn),
            _EMPTY,
            _project,
        )
        self.assertEqual((query.db_url, query.conn), (DB_URL, conn))
        self.assertIs(query.connect_fn, connect)

    def test_an_omitted_url_is_the_configured_one(self) -> None:
        with configured_db_url():
            query = _support.answer_read(_support.CONFIGURED, _EMPTY, _project)
        self.assertEqual(query.db_url, DB_URL)

    def test_no_match_or_no_database_never_dials(self) -> None:
        # A selection no row can match and a database nobody configured are
        # both settled before a connection is opened: the factory below
        # raises if it is ever called.
        connection = FakeConnect().as_read_connection
        for configured, excluded in ((DB_URL, True), (None, False)):
            with self.subTest(configured=configured, excluded=excluded), configured_db_url(configured):
                self.assertEqual(
                    _support.answer_read(connection, _EMPTY, _project, excluded=excluded),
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
                declared = inspect.signature(read, eval_str=True).parameters
                connection = declared["connection"]
                self.assertLessEqual(len(declared), _MAX_ARGUMENTS)
                self.assertEqual(
                    (connection.kind, connection.annotation, connection.default),
                    (inspect.Parameter.KEYWORD_ONLY, _support.ReadConnection, _support.CONFIGURED),
                )
                expected = [] if read.__name__ in _SOURCE_READS else ["filters"]
                self.assertEqual(_positional(read), expected)

    def test_the_skeleton_takes_one_bound_projection(self) -> None:
        # Each read binds its own inputs into the projection it hands over, so
        # the shared skeleton takes a fixed, short argument list.
        declared = inspect.signature(_support.answer_read).parameters.values()
        self.assertLessEqual(len(declared), _MAX_ARGUMENTS)
        self.assertNotIn(inspect.Parameter.VAR_POSITIONAL, [parameter.kind for parameter in declared])

    def test_filters_are_typed_and_default_to_none(self) -> None:
        for read in _public_reads():
            if read.__name__ in _SOURCE_READS:
                continue
            with self.subTest(read=read.__name__):
                filters = inspect.signature(read, eval_str=True).parameters["filters"]
                default = inspect.Parameter.empty if read.__name__ == _REQUIRED_FILTERS else UNFILTERED
                self.assertEqual((filters.annotation, filters.default), (WindowFilters, default))

    def test_each_option_is_typed_with_its_default(self) -> None:
        for read in _public_reads():
            with self.subTest(read=read.__name__):
                options = {
                    name: (parameter.annotation, parameter.default)
                    for name, parameter in inspect.signature(read, eval_str=True).parameters.items()
                    if name not in _READ_PARAMETERS
                }
                self.assertEqual(options, _OPTIONS.get(read.__name__, {}))


if __name__ == "__main__":
    unittest.main()
