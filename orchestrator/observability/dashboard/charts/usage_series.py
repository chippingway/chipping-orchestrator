# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The days a usage figure spans and the height each of its stacks reaches.

Backends are sorted because their order is the legend's order and picks the
color of one `BACKEND_COLORS` does not name: an unordered set could repaint
the chart between two loads of the same window.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

from orchestrator.observability.analytics.query.cost_cohorts import CostCohort
from orchestrator.observability.dashboard.charts.usage_bands import (
    BACKEND_MODE,
    BackendDailyTokens,
    DailyTokenValues,
    daily_token_total,
    empty_token_bucket,
)


@dataclass(frozen=True)
class UsageChartData:
    """A window's per-day buckets and the days they are drawn along.

    `costs` holds each day the series read a cost cohort for, and `unknown_runs` each day's runs of unknown token
    total the drawn stack leaves out.
    """

    daily: DailyTokenValues
    days: Sequence[date]
    costs: Mapping[date, CostCohort] = field(default_factory=dict)
    unknown_runs: Mapping[date, int] = field(default_factory=dict)


@dataclass(frozen=True)
class UsageAxisRanges:
    """The maxima the token and cost axes are each scaled to."""

    token_top: float
    cost_top: float


def date_axis(days: Sequence[date]) -> list:
    """Return the day span as the x values a trace is added with."""
    return list(days)


def ensure_backend_days(
    daily: DailyTokenValues,
    backend_rows_by_day: BackendDailyTokens,
) -> None:
    """Give every day the per-backend read saw a bucket on the axis."""
    for day in backend_rows_by_day:
        daily.setdefault(day, empty_token_bucket())


def backend_names(
    backend_rows_by_day: BackendDailyTokens,
) -> list[str]:
    """Return every backend the window holds, in a stable draw order."""
    return sorted(
        {
            backend
            for by_backend in backend_rows_by_day.values()
            for backend in by_backend
        }
    )


def usage_stack_totals(
    days: Sequence[date],
    daily: DailyTokenValues,
    *,
    backend_rows_by_day: BackendDailyTokens | None,
    mode: str,
) -> list[float]:
    """Return each day's stack height, measured in the drawn mode."""
    if mode == BACKEND_MODE and backend_rows_by_day:
        return [sum(backend_rows_by_day.get(day, {}).values()) for day in days]
    return [daily_token_total(daily[day]) for day in days]
