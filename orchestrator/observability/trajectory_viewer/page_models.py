# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The two frozen shapes one run of this page is carried by.

How many runs the file held is a property rather than a stored field, so a page
cannot be constructed claiming a total the runs it carries disagree with.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from orchestrator.observability.trajectory_viewer.filter_models import FilterOptions
from orchestrator.observability.trajectory_viewer.runs import TrajectoryRun


@dataclass(frozen=True)
class _TrajectoryFilters:
    """What the sidebar answered, in the terms the run filter takes."""

    repo: str | None
    backends: Sequence[str] | None
    agent_roles: Sequence[str] | None
    stages: Sequence[str] | None
    issue: int | None
    query: str
    hide_fixtures: bool


@dataclass(frozen=True)
class _TrajectoryPage:
    """One read of the file: where it came from, and what it offers."""

    log_path: Path | None
    runs: Sequence[TrajectoryRun]
    options: FilterOptions
    fixture_total: int

    @property
    def total(self) -> int:
        """Report how many runs the file held, before any narrowing."""
        return len(self.runs)
