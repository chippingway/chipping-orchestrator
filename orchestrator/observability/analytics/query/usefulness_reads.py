# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The review usefulness read: developer scores of automated review findings, linked, with their coverage.

`get_review_usefulness` binds its keyword call, resolves the connection
behind it, and answers from two scans of `analytics_events`
(`observation_scans`): the observation records in the selected window,
repository, and issue, then the run records they name. It is called by an
operator or an analysis outside the polling process and nothing in the
workflow reads it, so a score never decides anything.

A database that is not configured -- with no caller-owned connection to fall
back on -- answers the empty model without dialing, as every other read here
does, and a selection holding no observation record skips the run scan.
"""
from __future__ import annotations

from typing import Any

from orchestrator.observability.analytics.query.observation_scans import observation_records, recorded_runs
from orchestrator.observability.analytics.query.requests import (
    REVIEW_USEFULNESS_SIGNATURE,
    bind_read_request,
    resolve_read_query,
    window_filters,
)
from orchestrator.observability.analytics.query.usefulness_links import linked_usefulness
from orchestrator.observability.analytics.query.usefulness_models import ReviewUsefulness

_SIGNATURE = REVIEW_USEFULNESS_SIGNATURE.replace(return_annotation="ReviewUsefulness")


def get_review_usefulness(*args: Any, **kwargs: Any) -> ReviewUsefulness:
    """Return the selected window's review observations linked, scored by rubric, and beside the runs they name."""
    request = bind_read_request(_SIGNATURE, args, kwargs)
    query = resolve_read_query(request)
    if not query.available:
        return ReviewUsefulness()
    filters = window_filters(request)
    observed = observation_records(query, filters)
    if not observed:
        return ReviewUsefulness()
    return linked_usefulness(observed, recorded_runs(query, filters))


get_review_usefulness.__signature__ = _SIGNATURE
