# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The by-age prune that keeps both JSONL sinks bounded.

The two sinks are pruned separately all the way down -- each reads its own path and retention knob, and
each takes its own lock (`sink`) -- so an operator can keep trajectories for a week and
analytics for a year. The scan and rewrite steps beneath them are shared, which is what keeps
the two answering the same way about a malformed line or a full disk.
"""

from __future__ import annotations

from datetime import datetime

from orchestrator.observability.analytics import config as analytics_config
from orchestrator.observability.analytics.retention_rewrite import (
    prune_jsonl_records,
)
from orchestrator.observability.analytics.sink import (
    ANALYTICS_FILE_LOCK,
    TRAJECTORY_FILE_LOCK,
    log,
)


def prune_with_retention_logging() -> None:
    """Drop analytics records past `ANALYTICS_RETENTION_DAYS` and log the
    count when any went.

    A runaway programming error here must not abort the polling loop --
    analytics is observability, never authoritative workflow state -- so
    any exception is logged and swallowed.
    """
    try:
        removed = prune_old_records()
    except Exception:  # noqa: BLE001 - observability may never abort the polling loop
        log.exception("analytics retention prune raised; continuing")
        return
    if removed:
        log.info("analytics retention prune removed %d record(s)", removed)


def prune_old_records(*, now: datetime | None = None) -> int:
    """Remove records whose `ts` is older than `ANALYTICS_RETENTION_DAYS` from
    `ANALYTICS_LOG_PATH`, and return how many went (`prune_jsonl_records`).
    """
    settings = analytics_config.live_settings()
    return prune_jsonl_records(
        settings.log_path,
        settings.retention_days,
        ANALYTICS_FILE_LOCK,
        now,
    )


def prune_trajectory_records(*, now: datetime | None = None) -> int:
    """Remove trajectory records older than `TRAJECTORY_RETENTION_DAYS` from
    `TRAJECTORY_LOG_PATH`, and return how many went (`prune_jsonl_records`).
    """
    settings = analytics_config.live_settings()
    return prune_jsonl_records(
        settings.trajectory_log_path,
        settings.trajectory_retention_days,
        TRAJECTORY_FILE_LOCK,
        now,
    )
