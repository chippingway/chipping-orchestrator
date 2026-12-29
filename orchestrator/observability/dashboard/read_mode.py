# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How a page's reads are issued, and what it says when they cannot be.

The flag is parsed once, at this module's import: an operator turns the fan-out
on by restarting the Streamlit process rather than mid-session. The check for a database URL
reads it inside the call instead, so it answers for the settings holder
in place now rather than the one this module happened to be imported alongside.
"""
from __future__ import annotations

import os

from orchestrator.observability.analytics import config as analytics_config

PARALLEL_READS_ENV = "DASHBOARD_PARALLEL_READS"
PARALLEL_READS_MAX_WORKERS = 8
TRUTHY = frozenset(("1", "true", "on", "yes"))
UNCONFIGURED_DB_MESSAGE = (
    "`ANALYTICS_DB_URL` is not configured. Set it in your environment "
    "(see `.env.example.advanced` and `docs/configuration.md`) and "
    "reload the dashboard to view analytics."
)


def parse_parallel_reads_flag() -> bool:
    """Read the fan-out knob out of the environment: on for a `TRUTHY` spelling, off for anything else."""
    raw_flag = os.environ.get(PARALLEL_READS_ENV, "").strip().lower()
    return raw_flag in TRUTHY


DASHBOARD_PARALLEL_READS = parse_parallel_reads_flag()


def dashboard_parallel_reads_enabled() -> bool:
    """Whether this process's page loads issue their reads in parallel."""
    return DASHBOARD_PARALLEL_READS


def db_unconfigured_message() -> str | None:
    """The refusal a page shows when no analytics database is configured, else `None`."""
    if analytics_config.live_settings().db_url:
        return None
    return UNCONFIGURED_DB_MESSAGE
