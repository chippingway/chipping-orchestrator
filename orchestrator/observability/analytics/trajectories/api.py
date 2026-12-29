# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The trajectory sink's append entry point, under that sink's own lock."""

from __future__ import annotations

from orchestrator.observability.analytics import config as analytics_config
from orchestrator.observability.analytics.sink import (
    TRAJECTORY_FILE_LOCK,
    append_jsonl_record,
)


def append_trajectory_record(record: dict) -> None:
    """Append one JSONL line to the configured trajectory sink."""
    append_jsonl_record(
        analytics_config.live_settings().trajectory_log_path,
        TRAJECTORY_FILE_LOCK,
        record,
    )
