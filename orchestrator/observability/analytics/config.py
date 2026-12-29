# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How an adapter reads an analytics knob back, and off which holder.

`Settings` is the view the six sink and database knobs are read through, and
the two ways it is entered are what settle whose values answer:
`settings_on` for the holder a caller hands it, `live_settings` for whichever
the settings module name resolves to now. The sync alone can read its two
knobs without either (`sync.run._configured`).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Settings:
    """The six knobs as they stand on one settings holder.

    A view rather than a snapshot: each property reads its own attribute when
    asked, so a value patched between two reads reaches the second one, a
    short-circuited condition costs only the knob it actually evaluated, and a
    holder carrying just the knobs its caller touches stays usable.
    """

    holder: Any

    @property
    def log_path(self) -> Path | None:
        return self.holder.ANALYTICS_LOG_PATH

    @property
    def retention_days(self) -> int:
        return self.holder.ANALYTICS_RETENTION_DAYS

    @property
    def db_url(self) -> str | None:
        return self.holder.ANALYTICS_DB_URL

    @property
    def track_skill_triggers(self) -> bool:
        return self.holder.TRACK_SKILL_TRIGGERS

    @property
    def trajectory_log_path(self) -> Path | None:
        return self.holder.TRAJECTORY_LOG_PATH

    @property
    def trajectory_retention_days(self) -> int:
        return self.holder.TRAJECTORY_RETENTION_DAYS


def settings_on(holder: Any) -> Settings:
    """Read the knobs off the settings holder a caller is bound to.

    *Which* holder is a caller's own question: one bound to a re-imported
    holder is answered by the environment that holder was built for, where the
    current holder would hand it the process-wide values.
    """
    return Settings(holder)


def live_settings() -> Settings:
    """Read the knobs off whichever settings holder the name resolves to.

    The holder is imported inside the call rather than bound here, so nothing
    pays for the process configuration behind it until this is called.
    """
    from orchestrator.observability.analytics import settings

    return settings_on(settings)


def resolve_db_url(db_url: str | None) -> str | None:
    """Resolve one read's database URL: the explicit argument, else the knob."""
    if db_url is None:
        return live_settings().db_url
    return db_url
