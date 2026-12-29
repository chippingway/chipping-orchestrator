# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The review usefulness read: developer scores of automated review findings, linked, with their coverage.

What it links, counts, and leaves unknown is in the review usefulness read
section behind `docs/observability.md#analytics-database-analytics-db`.
"""
from __future__ import annotations

from orchestrator.observability.analytics.query.execution import ReadQuery
from orchestrator.observability.analytics.query.filters import UNFILTERED, WindowFilters
from orchestrator.observability.analytics.query.observation_scans import observation_records, recorded_runs
from orchestrator.observability.analytics.query.requests import CONFIGURED, ReadConnection, answer_read
from orchestrator.observability.analytics.query.usefulness_links import linked_usefulness
from orchestrator.observability.analytics.query.usefulness_models import ReviewUsefulness


def get_review_usefulness(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
) -> ReviewUsefulness:
    """Return the selected window's review observations linked, scored by rubric, and beside the runs they name.

    Raises `ValueError` when `filters` carries an event or stage selection.
    """
    if filters.events is not None or filters.stages is not None:
        raise ValueError("the review usefulness read pins the events it scans and takes no event or stage selection")
    return answer_read(connection, ReviewUsefulness(), lambda query: _linked_usefulness(query, filters))


def _linked_usefulness(query: ReadQuery, filters: WindowFilters) -> ReviewUsefulness:
    observed = observation_records(query, filters)
    if not observed:
        return ReviewUsefulness()
    return linked_usefulness(observed, recorded_runs(query, filters))
