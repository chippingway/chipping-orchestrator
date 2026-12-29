# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The rows a read hands back bucketed by when the work happened.

Each row here is one time cell -- a day, or an hour of a weekday -- and carries
the volume measured in it rather than a rate derived from it. Why unknown token
totals are counted apart is `token_totals`' to say.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class BackendDailyTokensRow:
    """One `(day, backend, total_tokens)` cell of the per-backend daily
    token series.
    """

    day: date
    backend: str
    total_tokens: int
    unknown_token_runs: int = 0


@dataclass(frozen=True)
class HourlyHeatmapPoint:
    """One (weekday, hour, count, total_tokens) cell of the 7x24
    activity matrix.

    `weekday` follows Postgres `EXTRACT(DOW)` which is 0=Sunday;
    both it and `hour` are read in the zone the caller's offset names.
    `count` is the per-cell event count; the two token fields cover
    the cell's agent runs alone.
    """

    weekday: int
    hour: int
    count: int
    total_tokens: int = 0
    unknown_token_runs: int = 0


@dataclass(frozen=True)
class ThroughputDayRow:
    """One day's resolved / rejected throughput count: the
    `stage_enter` rows whose `stage` is `done` (resolved) or
    `rejected` (closed without merge), grouped by day.
    """

    day: date
    resolved: int = 0
    rejected: int = 0
