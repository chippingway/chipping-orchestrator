# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one page load reads: the table of reads, the two waves it is drawn in, and their keys.

`PageRead` names every read once, and a panel looks its result up by that
name. `PAGE_READS` is the table those names key: the query read each one
issues, the wave it belongs to, the window it is keyed by, and the options it
passes beside the key. Adding a read to the page is one name, one row, and the
panel that looks it up.

The wave split is what lets the page paint before the load finishes: the first
wave is exactly the reads the chrome above the fold is reduced from, so the
topbar, the KPI strip, and the window banner can render while the eleven panels
beneath them are still being read. A read moved between waves changes what
renders early, which is a decision about the page rather than about the panel
it feeds, so the column sits here rather than beside the sections.

Nothing is read while a wave is built. Each task is a name and the cached
issue with its arguments already bound, because a parallel load runs those
callables on worker threads, and a thread that is not the one Streamlit renders
on may not write to the page. The heatmap is the one row whose options are not
fixed: a display offset changes which cell a row is counted into rather than
which rows the window holds, so it travels beside the key instead of inside it.

Every task goes through one cached function, `issue_page_read`, and its read's
name is one of the arguments that function is cached on, so two reads under the
same key never share an entry. The TTL is the one number caching carries.
Streamlit reruns the whole script on every widget interaction, so an uncached
wave would put eighteen queries on Postgres for each nudge of the filter bar. A
minute bounds the other direction: a window nobody changes goes back to
Postgres on the first rerun after that minute is up, so newly synced events
reach a page left open on it within one, and every rerun until then is
answered out of the cache.

The keys are built as a pair, because the delta pills and the cost-trend banner
report this window against the one before it. Both carry the same repo, event,
stage, and issue selections, and the earlier span is measured by the window
owner's own arithmetic, so the two windows a page compares cannot end up
narrowed differently.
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

# How many of the newest agent runs the run listing shows; the reliability
# tiles above it are reduced from the window's own totals, so a long window
# never undercounts them.
RECENT_AGENT_EXIT_LIMIT = 100

TZ_OFFSET_OPTION = "tz_offset_hours"

_NO_OPTIONS: Mapping[str, Any] = MappingProxyType({})


class PageRead(StrEnum):
    """The name each of a page's reads is issued and looked up under."""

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
    """One read of the page: the query read, its wave, its window, and its fixed options."""

    read: Callable[..., Any]
    first_wave: bool = False
    previous_window: bool = False
    display_offset: bool = False
    options: Mapping[str, Any] = _NO_OPTIONS


# The page's reads in the order each wave issues them. The previous window is
# answered by the KPI-only rollup rather than the full summary, because the
# delta pills and the cost-trend banner want a handful of scalars and the heavy
# shape would put a second whole-window scan on every cold load. The spend table
# is cut to the ranking depth the KPI owner draws, cost-first.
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
        options=MappingProxyType({"limit": RECENT_AGENT_EXIT_LIMIT}),
    ),
    PageRead.COMPACTION_TOTALS: TableRow(breakdown_reads.get_compaction_totals),
    PageRead.ISSUES_ROWS: TableRow(
        raw_reads.get_issues,
        options=MappingProxyType({
            "limit": kpis.DEFAULT_EXPENSIVE_LIMIT,
            "sort_by": issue_summaries.SORT_BY_COST,
        }),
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
    options = dict(row.options)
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


def build_read_keys(
    *,
    window: windows.DateWindow,
    repo_filter: str | None,
    event_filter: Sequence[str] | None,
    stage_filter: Sequence[str] | None,
    issue_filter: int | None,
) -> tuple[WindowFilters, WindowFilters]:
    """Build the current and previous-window keys, narrowed by the same selections."""
    key = WindowFilters(
        start=window.start,
        end=window.end,
        repo=repo_filter,
        events=event_filter,
        stages=stage_filter,
        issue=issue_filter,
    )
    earlier = windows.previous_window(window)
    return key, replace(key, start=earlier.start, end=earlier.end)
