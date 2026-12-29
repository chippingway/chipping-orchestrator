# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the six analytics knobs parse to, in the spellings an operator writes.

One owner for the environment the analytics and trajectory sinks are
configured by: where each JSONL file is written and whether it is written at
all, how long the records in it are kept, whether an `agent_exit` record
carries skill evidence, and the libpq URL the Postgres surfaces dial. The disable
vocabulary is shared -- an empty value and the sentinels `off` / `disabled` /
`none` (case-insensitive) turn a path or URL knob off -- so what "off" spells
is settled once.

Every parse reads the environment inside the call, never at this module's
import, so a holder rebuilt against a patched environment resolves to what
that environment implies. Only the sink path's default reaches the
orchestrator's configuration, and only when the environment leaves the path
unset.
"""

from __future__ import annotations

import os
from pathlib import Path

_DISABLED_SENTINELS = ("off", "disabled", "none")

_TRUTHY_SPELLINGS = ("1", "true", "on", "yes")


def _explicit_path(raw: str | None) -> Path | None:
    """Read one path knob whose value is an operator's explicit opt-in.

    Disabled for an unset variable, an empty value, or a disable sentinel. The
    two path knobs differ only in what an *unset* variable means, so the rest
    of the vocabulary is settled here once.
    """
    if raw is None:
        return None
    stripped = raw.strip()
    if not stripped or stripped.lower() in _DISABLED_SENTINELS:
        return None
    return Path(stripped)


def parse_log_path() -> Path | None:
    """Resolve `ANALYTICS_LOG_PATH` from the environment.

    Unset -> `analytics.jsonl` under `config.LOG_DIR`; a disable spelling ->
    None.

    A value the environment already holds answers without the orchestrator's
    configuration, whose import validates the polling settings and exits
    without a `REPOS` naming existing clones in an installed package: an
    explicit path is no reason to need either. Only an unset variable imports
    `config`, whose `.env` may set it, so the variable is read again after the
    import; only a path set nowhere takes the default.
    """
    raw = os.environ.get("ANALYTICS_LOG_PATH")
    if raw is None:
        from orchestrator import config

        raw = os.environ.get("ANALYTICS_LOG_PATH")
        if raw is None:
            return config.LOG_DIR / "analytics.jsonl"
    return _explicit_path(raw)


def parse_retention_days() -> int:
    """Resolve `ANALYTICS_RETENTION_DAYS` from the environment.

    Default 90 days. 0 (or any non-positive value) keeps raw data
    indefinitely.
    """
    return int(os.environ.get("ANALYTICS_RETENTION_DAYS", "90"))


def parse_db_url() -> str | None:
    """Resolve `ANALYTICS_DB_URL` from the environment.

    Unset or a disable spelling -> None, no default URL (`query.requests.answer_read` says which reads still answer);
    a real URL passes through, surrounding whitespace stripped.
    """
    raw = os.environ.get("ANALYTICS_DB_URL", "").strip()
    if not raw or raw.lower() in _DISABLED_SENTINELS:
        return None
    return raw


def parse_track_skill_triggers() -> bool:
    """Resolve `TRACK_SKILL_TRIGGERS` from the environment.

    Off by default *because* the sink itself is default-on
    (`ANALYTICS_LOG_PATH` -> `LOG_DIR/analytics.jsonl`): an on-by-default
    switch would silently add skill fields to every default install's records.
    Truthy spellings match `orchestrator.config`'s other boolean knobs: `1` / `true` /
    `on` / `yes` (case-insensitive).
    """
    raw = os.environ.get("TRACK_SKILL_TRIGGERS", "off")
    return raw.strip().lower() in _TRUTHY_SPELLINGS


def parse_trajectory_log_path() -> Path | None:
    """Resolve `TRAJECTORY_LOG_PATH` from the environment.

    Opt-in / default off: unlike `ANALYTICS_LOG_PATH` (which defaults to a
    path under `config.LOG_DIR`), an *unset* `TRAJECTORY_LOG_PATH` disables
    the trajectory sink, as a disable spelling does.
    """
    return _explicit_path(os.environ.get("TRAJECTORY_LOG_PATH"))


def parse_trajectory_retention_days() -> int:
    """Resolve `TRAJECTORY_RETENTION_DAYS` from the environment.

    Default 90 days, matching `ANALYTICS_RETENTION_DAYS`. 0 (or any
    non-positive value) keeps trajectories indefinitely.
    """
    return int(os.environ.get("TRAJECTORY_RETENTION_DAYS", "90"))
