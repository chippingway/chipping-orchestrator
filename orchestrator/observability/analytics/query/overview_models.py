# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a page frames one window with, before any breakdown of it."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from orchestrator.observability.analytics.query.cost_cohorts import EMPTY_COST_COHORT, CostCohort


@dataclass(frozen=True)
class FilterOptions:
    """Distinct values for the dashboard filter dropdowns.

    Tuples (not lists) so the result is hashable and obviously
    immutable to callers that cache it. Empty tuples are the result of an
    empty table, and the read's empty answer (`requests.answer_read`).
    """

    repos: tuple[str, ...] = ()
    events: tuple[str, ...] = ()
    stages: tuple[str, ...] = ()
    backends: tuple[str, ...] = ()
    agent_roles: tuple[str, ...] = ()


@dataclass(frozen=True)
class DataExtent:
    """Earliest and latest event timestamps in the table.

    Both fields are `None` when the table is empty, and in the read's empty answer (`requests.answer_read`).
    """

    min_ts: datetime | None = None
    max_ts: datetime | None = None


@dataclass(frozen=True)
class Summary:
    """Aggregate counts for a date-bounded window.

    Zero-valued by default, which is the read's empty answer (`requests.answer_read`).
    `total_agent_runs` / `failed_agent_runs` count `event = 'agent_exit'` rows (and the failing subset).
    Why `unknown_token_runs` stands beside `total_tokens` is `token_totals`' to say.
    """

    total_events: int = 0
    distinct_issues: int = 0
    distinct_repos: int = 0
    by_event: dict[str, int] = field(default_factory=dict)
    by_stage: dict[str, int] = field(default_factory=dict)
    total_agent_runs: int = 0
    failed_agent_runs: int = 0
    timed_out_agent_runs: int = 0
    cost: CostCohort = EMPTY_COST_COHORT
    total_tokens: int = 0
    unknown_token_runs: int = 0


@dataclass(frozen=True)
class TimeSeriesPoint:
    """One (day, event, count) cell of the daily time-series.

    `cache_tokens` and `output_tokens` are the counters inside the known
    `total_tokens`. A run whose total is unknown is in none of the three and
    is counted in `unknown_token_runs` instead.
    """

    day: date
    event: str
    count: int
    cost: CostCohort = EMPTY_COST_COHORT
    total_tokens: int = 0
    unknown_token_runs: int = 0
    cache_tokens: int = 0
    output_tokens: int = 0

    @property
    def uncached_input_tokens(self) -> int:
        """The known total less its cache and output counters, never below zero."""
        return max(self.total_tokens - self.cache_tokens - self.output_tokens, 0)
