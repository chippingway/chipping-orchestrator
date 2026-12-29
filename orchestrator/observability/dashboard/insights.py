# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The observation a page is interrupted with, and the ratio it is raised at."""
from __future__ import annotations

from dataclasses import dataclass

from orchestrator.observability.analytics.query.overview_models import Summary

FAILURE_RATE_BANNER_THRESHOLD = 0.1


@dataclass(frozen=True)
class InsightBanner:
    """A single banner line displayed at the top of the page.

    `severity` is one of `success` / `info` / `warning` / `error`.
    """

    severity: str
    message: str


def compute_insights(summary: Summary) -> list[InsightBanner]:
    """The banner a failure rate at or past `FAILURE_RATE_BANNER_THRESHOLD` raises, else an empty list."""
    banners: list[InsightBanner] = []
    if summary.total_agent_runs > 0:
        rate = summary.failed_agent_runs / summary.total_agent_runs
        if rate >= FAILURE_RATE_BANNER_THRESHOLD:
            rate *= 100
            banners.append(
                InsightBanner(
                    severity="error",
                    message=(
                        f"{summary.failed_agent_runs} of "
                        f"{summary.total_agent_runs} agent runs failed "
                        f"({rate:.0f}%)."
                    ),
                )
            )
    return banners
