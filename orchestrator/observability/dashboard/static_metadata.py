# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The extent and filter vocabulary a page opens before any window exists."""
from __future__ import annotations

from typing import Any

from orchestrator.observability.analytics.query import connections, raw_reads
from orchestrator.observability.dashboard import scoped_reads

STATIC_METADATA_TTL_SECONDS = 300


def read_data_extent():
    """Read the recorded span a window preset is anchored and clamped to."""
    return scoped_reads.scoped_read(raw_reads.get_data_extent)


def read_filter_options():
    """Read the repo, event, and stage values the sidebar offers."""
    return scoped_reads.scoped_read(raw_reads.get_filter_options)


def read_static_metadata(*, st: Any):
    """Read the extent and the filter options, each cached; an `AnalyticsReadError` draws one banner and stops."""
    cached_extent = st.cache_data(
        show_spinner=False,
        ttl=STATIC_METADATA_TTL_SECONDS,
    )(read_data_extent)
    cached_options = st.cache_data(
        show_spinner=False,
        ttl=STATIC_METADATA_TTL_SECONDS,
    )(read_filter_options)
    try:
        return cached_extent(), cached_options()
    except connections.AnalyticsReadError as error:
        st.error(
            "Could not load analytics filter options: "
            f"{error}. Verify `ANALYTICS_DB_URL` and that the Postgres "
            "service is reachable, then reload."
        )
        st.stop()
