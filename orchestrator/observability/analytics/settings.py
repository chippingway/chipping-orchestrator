# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The six knobs as parsed for this process, and where a caller patches one.

One settings holder for both sinks, the retention prunes, and the Postgres
surfaces: the values the `environment` owner parses, bound once at this
module's import under the names the whole analytics tree reads them back by.
Binding them here rather than re-reading the environment per call is the
environment contract an operator has -- a knob takes effect when the process
starts, and a value patched on this module is what every read after it
observes.

This is the one module under the analytics owners that reaches
`orchestrator.config`, for two answers it gives: the `.env` its import loads
into the environment, which may set any knob below, and the default analytics
sink under its `LOG_DIR`. A launch environment that sets both
`ANALYTICS_LOG_PATH` and `ANALYTICS_DB_URL` -- the whole of what a sync reads
-- asks it for neither, so the knobs are parsed off that environment alone and
the configuration is not imported: no `.env` is loaded, and no `REPOS` or
clone is needed, as an installed package's import of it would otherwise
require. Any other environment imports it first, so a host process keeps
its `.env` and its default, and that import refuses the polling settings it
refuses in every other process. Nothing on the recording path imports this
holder: `config.live_settings` names it inside the call, so a producer that
appends a record pays for the process configuration when it writes rather
than when it imports.
"""

from __future__ import annotations

import importlib
import os
from pathlib import Path

from orchestrator.observability.analytics import environment

# What a sync reads, which a launch environment configuring it whole sets.
_SYNC_KNOBS = ("ANALYTICS_LOG_PATH", "ANALYTICS_DB_URL")


def _load_host_configuration() -> None:
    """Import the orchestrator's configuration unless the environment configures a sync whole."""
    if not all(knob in os.environ for knob in _SYNC_KNOBS):
        importlib.import_module("orchestrator.config")


_load_host_configuration()

ANALYTICS_LOG_PATH: Path | None = environment.parse_log_path()

ANALYTICS_RETENTION_DAYS: int = environment.parse_retention_days()

ANALYTICS_DB_URL: str | None = environment.parse_db_url()

TRACK_SKILL_TRIGGERS: bool = environment.parse_track_skill_triggers()

TRAJECTORY_LOG_PATH: Path | None = environment.parse_trajectory_log_path()

TRAJECTORY_RETENTION_DAYS: int = environment.parse_trajectory_retention_days()
