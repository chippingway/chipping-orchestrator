# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The numbers a window is summarized by, beneath the banners it opens with."""
from __future__ import annotations

from collections.abc import Sequence

from orchestrator.observability.analytics.query.cost_cohorts import CostCohort, fold_cohorts
from orchestrator.observability.analytics.query.cost_models import ReviewRoundBucketRow
from orchestrator.observability.analytics.query.overview_models import Summary
from orchestrator.observability.analytics.query.run_models import IssueSummaryRow

DEFAULT_EXPENSIVE_LIMIT = 8

# Bucket strings the review-round breakdown emits whose runs are
# "rework" (i.e. happened after the initial pass). Used to compute the
# rework share KPI. Listed one by one, as `review_rounds` groups them.
REWORK_BUCKETS: frozenset[str] = frozenset(
    ("1", "2", "3", "4", "5", "6+")
)


def kpi_delta(
    current: float, previous: float
) -> float | None:
    """Relative change vs the previous window.

    Returns `(current - previous) / previous` (e.g. `0.25` = +25%) or
    `None` when `previous` is zero / negative so the dashboard hides
    the delta indicator rather than rendering an infinity.
    """
    if previous <= 0:
        return None
    return (current - previous) / previous


def reliability_tile_data(
    summary: Summary,
    *,
    resolved: int = 0,
    rejected: int = 0,
) -> list[tuple[int, str, str]]:
    """`(value, label, tone)` triples for the six reliability tiles.

    The run tiles read `Summary`'s full-window aggregates, so a window with more
    than `read_plan.RECENT_AGENT_EXIT_LIMIT` rows never undercounts them.

    Tones (`"good"` / `"warn"` / `"bad"` / `""`) drive the CSS class
    applied to the tile.
    """
    total_runs = int(summary.total_agent_runs or 0)
    failed = int(summary.failed_agent_runs or 0)
    timed_out = int(summary.timed_out_agent_runs or 0)
    success_pct = (
        (1.0 - failed / total_runs) * 100
        if total_runs > 0 else float(0)
    )
    return [
        (total_runs, "Agent runs", ""),
        (f"{success_pct:.0f}%", "Success rate", "good"),
        (int(resolved), "Resolved", "good"),
        (int(rejected), "Rejected", "warn" if rejected else ""),
        (failed, "Failures", "warn" if failed else ""),
        (timed_out, "Timeouts", "bad" if timed_out else ""),
    ]


def top_expensive_issues(
    rows: Sequence[IssueSummaryRow],
    *,
    limit: int = DEFAULT_EXPENSIVE_LIMIT,
) -> list[IssueSummaryRow]:
    """The "where did spend go" rows, in the order the cost read ranked them, cut to `limit`."""
    if limit <= 0:
        return []
    return list(rows[:limit])


def rework_totals(
    rows: Sequence[ReviewRoundBucketRow],
) -> tuple[CostCohort, CostCohort]:
    """Return the `(all rounds, rework)` cohorts across review-round buckets.

    The rework cohort folds every row whose `bucket` is in
    `REWORK_BUCKETS` (i.e. review round >= 1); the other folds every
    row, the initial pass included.
    """
    total = fold_cohorts(row.cost for row in rows)
    rework = fold_cohorts(row.cost for row in rows if row.bucket in REWORK_BUCKETS)
    return total, rework
