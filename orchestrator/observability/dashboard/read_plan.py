# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one page load reads: the table of reads, the two waves it is drawn in, and their keys.

The waves and the cache the reads are issued through are in the dashboard section
behind `docs/observability.md#dashboard-orchestratorappsanalytics_dashboardpy`.

The heatmap's display offset is the one option
an operator picks: it changes which cell a row is counted into rather than
which rows the window holds, so it travels beside the key instead of inside it.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from functools import partial
from types import MappingProxyType
from typing import Any

from orchestrator.observability.analytics.query import (
    breakdown_reads,
    issue_summaries,
    raw_reads,
    rollup_reads,
    skill_reads,
)
from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.dashboard import fanout, kpis, scoped_reads, windows

WIDGET_CACHE_TTL_SECONDS = 60

RECENT_AGENT_EXIT_LIMIT = 100

TZ_OFFSET_OPTION = "tz_offset_hours"


class PageRead(StrEnum):
    """The name each read of the page's two waves is issued and looked up under."""

    SUMMARY = "summary"
    PREV_SUMMARY = "prev_summary"
    TS_POINTS = "ts_points"
    REVIEW_ROUND_ROWS = "review_round_rows"
    THROUGHPUT_ROWS = "throughput_rows"
    COST_COVERAGE_ROWS = "cost_coverage_rows"
    UNPRICED_REASON_ROWS = "unpriced_reason_rows"
    STAGE_ROWS = "stage_rows"
    AGENT_EXITS = "agent_exits"
    COMPACTION_TOTALS = "compaction_totals"
    ISSUES_ROWS = "issues_rows"
    BACKEND_ROWS = "backend_rows"
    REPO_ROWS = "repo_rows"
    HEATMAP_ROWS = "heatmap_rows"
    BACKEND_DAILY_ROWS = "backend_daily_rows"
    SKILL_ADOPTION_ROWS = "skill_adoption_rows"
    SKILL_ROWS = "skill_rows"
    SKILL_MATRIX_ROWS = "skill_matrix_rows"


@dataclass(frozen=True)
class TableRow:
    """One read of the page: the query read, its wave, its window, and its options.

    `options` is called each time the read is prepared, so an option read off
    another owner is the value that owner holds then.
    """

    read: Callable[..., Any]
    first_wave: bool = False
    previous_window: bool = False
    display_offset: bool = False
    options: Callable[[], Mapping[str, Any]] = dict


# The page's reads in the order each wave issues them.
PAGE_READS: Mapping[PageRead, TableRow] = MappingProxyType({
    PageRead.SUMMARY: TableRow(rollup_reads.get_summary, first_wave=True),
    PageRead.PREV_SUMMARY: TableRow(rollup_reads.get_kpi_prev, first_wave=True, previous_window=True),
    PageRead.TS_POINTS: TableRow(rollup_reads.get_time_series, first_wave=True),
    PageRead.REVIEW_ROUND_ROWS: TableRow(breakdown_reads.get_review_round_breakdown, first_wave=True),
    PageRead.THROUGHPUT_ROWS: TableRow(rollup_reads.get_throughput_breakdown, first_wave=True),
    PageRead.COST_COVERAGE_ROWS: TableRow(breakdown_reads.get_cost_coverage, first_wave=True),
    PageRead.UNPRICED_REASON_ROWS: TableRow(breakdown_reads.get_unpriced_reasons, first_wave=True),
    PageRead.STAGE_ROWS: TableRow(rollup_reads.get_stage_breakdown),
    PageRead.AGENT_EXITS: TableRow(
        raw_reads.get_recent_agent_exits,
        options=lambda: {"limit": RECENT_AGENT_EXIT_LIMIT},
    ),
    PageRead.COMPACTION_TOTALS: TableRow(breakdown_reads.get_compaction_totals),
    PageRead.ISSUES_ROWS: TableRow(
        raw_reads.get_issues,
        options=lambda: {"limit": kpis.DEFAULT_EXPENSIVE_LIMIT, "sort_by": issue_summaries.SORT_BY_COST},
    ),
    PageRead.BACKEND_ROWS: TableRow(rollup_reads.get_backend_efficiency),
    PageRead.REPO_ROWS: TableRow(rollup_reads.get_repo_breakdown),
    PageRead.HEATMAP_ROWS: TableRow(breakdown_reads.get_hourly_heatmap, display_offset=True),
    PageRead.BACKEND_DAILY_ROWS: TableRow(breakdown_reads.get_backend_daily_tokens),
    PageRead.SKILL_ADOPTION_ROWS: TableRow(skill_reads.get_skill_adoption),
    PageRead.SKILL_ROWS: TableRow(skill_reads.get_skill_trigger_rates),
    PageRead.SKILL_MATRIX_ROWS: TableRow(skill_reads.get_skill_trigger_matrix),
})

FIRST_WAVE = tuple(name for name, row in PAGE_READS.items() if row.first_wave)

SECOND_WAVE = tuple(name for name in PAGE_READS if name not in FIRST_WAVE)


@dataclass(frozen=True)
class DashboardReadPlan:
    first_wave: Sequence[fanout.NamedReader]
    second_wave: Sequence[fanout.NamedReader]
    parallel: bool
    started_at: float

    @property
    def total_reads(self) -> int:
        return len(self.first_wave) + len(self.second_wave)


def issue_page_read(name: PageRead, filters: WindowFilters, **options: Any) -> Any:
    """Run the table's read `name` under `filters` on this thread's analytics connection."""
    return scoped_reads.scoped_read(PAGE_READS[name].read, filters, **options)


def page_task(
    cached_read: Callable[..., Any],
    name: PageRead,
    keys: tuple[WindowFilters, WindowFilters],
    tz_offset_hours: int,
) -> fanout.NamedReader:
    """Name one table read and bind the key and options it is issued under, without issuing it."""
    row = PAGE_READS[name]
    options = dict(row.options())
    if row.display_offset:
        options[TZ_OFFSET_OPTION] = int(tz_offset_hours)
    key = keys[1] if row.previous_window else keys[0]
    return name, partial(cached_read, name, key, **options)


def widget_readers(
    *,
    st: Any,
    keys: tuple[WindowFilters, WindowFilters],
    tz_offset_choice: int,
) -> tuple[list[fanout.NamedReader], list[fanout.NamedReader]]:
    """Return the first and second cached read waves, in table order."""
    cached_read = st.cache_data(
        show_spinner=False,
        ttl=WIDGET_CACHE_TTL_SECONDS,
    )(issue_page_read)
    return (
        [page_task(cached_read, name, keys, tz_offset_choice) for name in FIRST_WAVE],
        [page_task(cached_read, name, keys, tz_offset_choice) for name in SECOND_WAVE],
    )


def build_read_keys(current: WindowFilters) -> tuple[WindowFilters, WindowFilters]:
    """Return `current` and the window before it, narrowed by the same selections."""
    earlier = windows.previous_window(windows.DateWindow(start=current.start, end=current.end))
    return current, replace(current, start=earlier.start, end=earlier.end)
