# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one page load reads, in which wave, under which key, and how it is cached.

Streamlit lives in the optional `dashboard` dependency group, so the cases
below hand a wave a stand-in cache that records what it was asked to cache and
keys each call on its arguments the way `st.cache_data` does: one cache per
wrapped function, one entry per distinct argument set. That is what makes a
built task readable -- the callable in it is the cached issue with its read's
name, key, and options already bound -- and what lets a case say that no two
reads share an entry without a Streamlit runtime.

The keys are built by the plan's own key builder over the window owner's
arithmetic rather than written out here, because what a wave owes a page is its
own keys passed through untouched.
"""

from __future__ import annotations

import unittest
from collections.abc import Callable
from contextlib import nullcontext
from types import MappingProxyType
from typing import Any
from unittest.mock import patch

from orchestrator.observability.analytics.query import (
    breakdown_reads,
    connection_cache,
    issue_summaries,
    raw_reads,
    rollup_reads,
    skill_reads,
)
from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.dashboard import kpis, read_plan, scoped_reads, windows
from tests.observability.analytics.query.query_fake_driver import FakeConnection
from tests.observability.dashboard.dashboard_test_support import MAY22, MAY28

_REPO = "acme/widgets"

_EVENTS = ("agent_exit", "stage_enter")

_ISSUE = 42

_TZ_OFFSET = 7

# How many reads one page load issues across both waves.
_TOTAL_READS = 18

_TTL_ONE_MINUTE = 60

# What a page load's own timer read when it started, which the plan carries so
# the load line can be logged against it.
_STARTED_AT = 12.5

_CACHE_OPTIONS = MappingProxyType({
    "show_spinner": False,
    "ttl": _TTL_ONE_MINUTE,
})

_SCOPE_ATTRIBUTE = "analytics_connection"

_SCOPED_READ_ATTRIBUTE = "scoped_read"

# The window a run reports over, and the two keys its reads are stored under:
# the run's own filters over that window, and over the equal-length span
# before it.
_WINDOW = windows.to_window(MAY22, MAY28)

_KEY, _PREV_KEY = read_plan.build_read_keys(
    WindowFilters(start=_WINDOW.start, end=_WINDOW.end, repo=_REPO, events=_EVENTS, issue=_ISSUE),
)

_NO_OPTIONS = MappingProxyType({})

PageRead = read_plan.PageRead

# Every read of the first wave: its name, the query read it issues, the key it
# is issued under, and the options beside that key. These seven are the reads
# the chrome above the fold -- the Cost details section among it -- is reduced
# from, so they are what has to come back before the page can paint anything.
# The previous window is answered by the KPI-only rollup, never the full
# summary, so a cold load does not pay for a second whole-window scan.
_FIRST_WAVE = (
    (PageRead.SUMMARY, rollup_reads.get_summary, _KEY, _NO_OPTIONS),
    (PageRead.PREV_SUMMARY, rollup_reads.get_kpi_prev, _PREV_KEY, _NO_OPTIONS),
    (PageRead.TS_POINTS, rollup_reads.get_time_series, _KEY, _NO_OPTIONS),
    (PageRead.REVIEW_ROUND_ROWS, breakdown_reads.get_review_round_breakdown, _KEY, _NO_OPTIONS),
    (PageRead.THROUGHPUT_ROWS, rollup_reads.get_throughput_breakdown, _KEY, _NO_OPTIONS),
    (PageRead.COST_COVERAGE_ROWS, breakdown_reads.get_cost_coverage, _KEY, _NO_OPTIONS),
    (PageRead.UNPRICED_REASON_ROWS, breakdown_reads.get_unpriced_reasons, _KEY, _NO_OPTIONS),
)

# The eleven the panels beneath that chrome are drawn from. The run list stops
# at the newest hundred, the spend table reads cost-first to the depth the KPI
# owner draws, and the heatmap carries the display offset beside the key,
# because an offset moves which cell a row is counted into rather than which
# rows the window holds.
_SECOND_WAVE = (
    (PageRead.STAGE_ROWS, rollup_reads.get_stage_breakdown, _KEY, _NO_OPTIONS),
    (PageRead.AGENT_EXITS, raw_reads.get_recent_agent_exits, _KEY, {"limit": 100}),
    (PageRead.COMPACTION_TOTALS, breakdown_reads.get_compaction_totals, _KEY, _NO_OPTIONS),
    (
        PageRead.ISSUES_ROWS,
        raw_reads.get_issues,
        _KEY,
        {"limit": kpis.DEFAULT_EXPENSIVE_LIMIT, "sort_by": issue_summaries.SORT_BY_COST},
    ),
    (PageRead.BACKEND_ROWS, rollup_reads.get_backend_efficiency, _KEY, _NO_OPTIONS),
    (PageRead.REPO_ROWS, rollup_reads.get_repo_breakdown, _KEY, _NO_OPTIONS),
    (PageRead.HEATMAP_ROWS, breakdown_reads.get_hourly_heatmap, _KEY, {"tz_offset_hours": _TZ_OFFSET}),
    (PageRead.BACKEND_DAILY_ROWS, breakdown_reads.get_backend_daily_tokens, _KEY, _NO_OPTIONS),
    (PageRead.SKILL_ADOPTION_ROWS, skill_reads.get_skill_adoption, _KEY, _NO_OPTIONS),
    (PageRead.SKILL_ROWS, skill_reads.get_skill_trigger_rates, _KEY, _NO_OPTIONS),
    (PageRead.SKILL_MATRIX_ROWS, skill_reads.get_skill_trigger_matrix, _KEY, _NO_OPTIONS),
)


class _FakeStreamlit:
    """The cache this owner reaches Streamlit for, and nothing else.

    Each wrapped function gets one cache keyed on the call's arguments, as
    `st.cache_data` keys an entry. A wave builder that wrote to the page would
    reach for `markdown`, `info`, or `plotly_chart` here and raise
    `AttributeError`: a parallel load runs these readers on worker threads, and
    only the main thread rendering between the two waves may write.
    """

    def __init__(self) -> None:
        self.cache_options: list[dict[str, Any]] = []
        self.entries: dict[tuple, Any] = {}

    def cache_data(self, **cache_options: Any) -> Callable[..., Any]:
        self.cache_options.append(cache_options)

        def decorator(reader: Callable[..., Any]) -> Callable[..., Any]:
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                return self.answer(reader, *args, **kwargs)

            return wrapper

        return decorator

    def answer(self, reader: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Answer one cached call, issuing `reader` only for an argument set not seen before."""
        entry = (reader.__qualname__, args, tuple(sorted(kwargs.items())))
        if entry not in self.entries:
            self.entries[entry] = reader(*args, **kwargs)
        return self.entries[entry]


class _RecordingScope:
    """Stand-in for the scope entry: records what each read was issued with and answers with the read itself."""

    def __init__(self) -> None:
        self.issued: list[tuple] = []

    def __call__(
        self,
        read: Callable[..., Any],
        filters: WindowFilters,
        **options: Any,
    ) -> Callable[..., Any]:
        self.issued.append((read, filters, options))
        return read


def _queries(conn: FakeConnection, tasks: dict[Any, Any]) -> dict[Any, int]:
    """Run each task once, in order, and count the statements each sent over `conn`."""
    counts = {}
    for name, task in tasks.items():
        before = len(conn.executed)
        task()
        counts[name] = len(conn.executed) - before
    return counts


class _PlanCase(unittest.TestCase):
    """Builds one page load's waves against the recording stand-ins."""

    def setUp(self) -> None:
        self.st = _FakeStreamlit()
        self.scope = _RecordingScope()

    def waves(self, tz_offset: Any = _TZ_OFFSET) -> Any:
        return read_plan.widget_readers(st=self.st, keys=(_KEY, _PREV_KEY), tz_offset_choice=tz_offset)

    def all_tasks(self) -> dict[Any, Any]:
        """Both waves' tasks, keyed by the name each result is looked up under."""
        first_wave, second_wave = self.waves()
        return dict((*first_wave, *second_wave))

    def issued(self, wave: Any) -> list[tuple]:
        """Each task run once: its name, then the read, key, and options it issued."""
        with patch.object(scoped_reads, _SCOPED_READ_ATTRIBUTE, self.scope):
            for _name, task in wave:
                task()
        calls = iter(self.scope.issued)
        return [(name, *next(calls)) for name, _task in wave]


class ReadTableTest(_PlanCase):
    """Which query read each name issues, in which wave, and under what."""

    def test_the_table_names_every_read_once(self) -> None:
        self.assertEqual(tuple(read_plan.PAGE_READS), tuple(PageRead))

    def test_the_first_wave_issues_its_seven_reads(self) -> None:
        # The pair comes back above-the-fold first, because the caller renders
        # the chrome between the waves: swapping the two would leave the topbar
        # waiting on the eleven panel reads it does not draw from.
        first_wave, _ = self.waves()

        self.assertEqual(self.issued(first_wave), list(_FIRST_WAVE))

    def test_the_second_wave_issues_its_eleven_reads(self) -> None:
        _, second_wave = self.waves()

        self.assertEqual(self.issued(second_wave), list(_SECOND_WAVE))

    def test_the_heatmap_offset_is_whole_hours(self) -> None:
        # The offset arrives off a Streamlit selector, so it is narrowed to
        # hours before it is bound: a float would make one wave's heatmap a
        # cache miss against the next on the same chosen zone.
        _, second_wave = self.waves(tz_offset=float(_TZ_OFFSET))

        heatmap = dict(second_wave)[PageRead.HEATMAP_ROWS]
        offset = heatmap.keywords[read_plan.TZ_OFFSET_OPTION]
        self.assertIsInstance(offset, int)
        self.assertEqual(offset, _TZ_OFFSET)

    def test_the_ranking_depth_is_read_at_call_time(self) -> None:
        # The spend table is cut to the depth the KPI owner draws as the page
        # is prepared, so the query binds the depth that owner holds then.
        conn = FakeConnection()
        depth = kpis.DEFAULT_EXPENSIVE_LIMIT + 1

        with (
            patch.object(kpis, "DEFAULT_EXPENSIVE_LIMIT", depth),
            patch.object(connection_cache, _SCOPE_ATTRIBUTE, lambda: nullcontext(conn)),
        ):
            self.all_tasks()[PageRead.ISSUES_ROWS]()

        _sql, bindings = conn.executed[-1]
        self.assertEqual(bindings[-1], depth)


class CachedIssueTest(_PlanCase):
    """Every task is cached for a minute, one entry per read."""

    def test_a_wave_is_cached_for_a_minute(self) -> None:
        # Streamlit reruns the whole script on every widget interaction, so an
        # uncached wave would put all eighteen queries on Postgres for each
        # nudge of the filter bar -- and without a spinner, because the load
        # is already bracketed by one the caller opens.
        self.waves()

        self.assertEqual(self.st.cache_options, [dict(_CACHE_OPTIONS)])
        self.assertEqual(read_plan.WIDGET_CACHE_TTL_SECONDS, _TTL_ONE_MINUTE)

    def test_reads_under_one_key_never_share_an_entry(self) -> None:
        # Seventeen of the reads share one key, so the read's name is what
        # keeps their cache entries apart. The connection never enters the
        # key: it is checked out of the thread's scope when a read runs, so
        # each read's first run queries the one socket that scope yielded, and
        # a second run of the same task is answered out of its own entry.
        conn = FakeConnection()
        tasks = self.all_tasks()

        with patch.object(connection_cache, _SCOPE_ATTRIBUTE, lambda: nullcontext(conn)):
            first_run = _queries(conn, tasks)
            second_run = _queries(conn, tasks)

        self.assertNotIn(0, first_run.values(), first_run)
        self.assertEqual(set(second_run.values()), {0}, second_run)
        self.assertEqual(len(self.st.entries), _TOTAL_READS)

    def test_building_a_wave_issues_nothing(self) -> None:
        # The caller hands the tasks to the fan-out, which decides whether they
        # run here or on a pool; a read issued while a wave is built would run
        # on neither.
        self.waves()

        self.assertEqual(self.st.entries, {})


class ReadPlanTest(_PlanCase):
    """The pair of keys a load's reads are stored under, and what the plan reports."""

    def test_current_and_previous_keys(self) -> None:
        # The delta pills and the cost-trend banner report this window against
        # the one before it, so both keys carry the same selections: a filter
        # applied to one of the two spans would compare unlike windows.
        earlier = windows.previous_window(_WINDOW)
        selections = {"repo": _REPO, "events": _EVENTS, "stages": None, "issue": _ISSUE}

        self.assertEqual(
            (_KEY, _PREV_KEY),
            (
                WindowFilters(start=_WINDOW.start, end=_WINDOW.end, **selections),
                WindowFilters(start=earlier.start, end=earlier.end, **selections),
            ),
        )

    def test_the_plan_counts_both_waves(self) -> None:
        # The load line is logged against this number, so a read added to
        # either wave has to be counted by it rather than by a literal.
        first_wave, second_wave = self.waves()

        plan = read_plan.DashboardReadPlan(
            first_wave=first_wave,
            second_wave=second_wave,
            parallel=False,
            started_at=_STARTED_AT,
        )

        self.assertEqual(plan.total_reads, _TOTAL_READS)


if __name__ == "__main__":
    unittest.main()
