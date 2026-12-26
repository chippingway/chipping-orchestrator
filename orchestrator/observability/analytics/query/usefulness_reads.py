# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The review usefulness read: developer scores of automated review findings, linked, with their coverage.

`get_review_usefulness` takes the `WindowFilters` it narrows by and the
`ReadConnection` it runs on, and answers from two scans of `analytics_events`
(`observation_scans`): the observation records in the selected window,
repository, and issue, then the run records they name. It pins the events it
scans, so it refuses a filter carrying an event or stage selection. It is
called by an operator or an analysis outside the polling process and nothing in
the workflow reads it, so a score never decides anything.

A database that is not configured -- with no caller-owned connection to fall
back on -- answers the empty model without dialing, as every other read here
does, and a selection holding no observation record skips the run scan.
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
