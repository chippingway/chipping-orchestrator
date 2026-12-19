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

This module reaches `orchestrator.config` for two answers it gives: the
`.env` its import loads into the environment, which may set any knob below,
and the default analytics sink under its `LOG_DIR`. It imports it before any
knob is parsed, whatever the launch environment exports, so every process
that binds this holder keeps its `.env` and its default and has its polling
settings validated by that import. The one other analytics setting read that
reaches it is `environment.parse_log_path`, which imports it inside the call
for an unset path's default; the credential redaction the observation and
trajectory writers run imports it too, inside the call, for the secret
redactor rather than for a setting. A replay given both of its own knobs
outlives that import's refusal and reads them without this holder: that is
the sync's request resolution, not a mode of this module. Nothing on the recording path
imports this holder: `config.live_settings` names it inside the call, so a
producer that appends a record pays for the process configuration when it
writes rather than when it imports.
"""

from __future__ import annotations

import importlib
from pathlib import Path

from orchestrator.observability.analytics import environment

importlib.import_module("orchestrator.config")

ANALYTICS_LOG_PATH: Path | None = environment.parse_log_path()

ANALYTICS_RETENTION_DAYS: int = environment.parse_retention_days()

ANALYTICS_DB_URL: str | None = environment.parse_db_url()

TRACK_SKILL_TRIGGERS: bool = environment.parse_track_skill_triggers()

TRAJECTORY_LOG_PATH: Path | None = environment.parse_trajectory_log_path()

TRAJECTORY_RETENTION_DAYS: int = environment.parse_trajectory_retention_days()
