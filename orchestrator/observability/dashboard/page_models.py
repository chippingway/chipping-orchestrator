# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The immutable state one render of the analytics page is threaded through.

Nothing under this package imports Streamlit or pandas, which live in the optional
``dashboard`` group: a render is handed the caller's own handles instead, as
``DashboardModules``.

The vocabulary these fields are annotated in is imported at runtime rather than
only for a type checker: postponed evaluation leaves an annotation as text, and
``get_type_hints`` resolves that text in the globals of the module the class
names, so a name bound for a checker alone raises for the caller reading it
back.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.analytics.query.overview_models import (
    DataExtent,
    Summary,
)
from orchestrator.observability.dashboard import read_plan, windows


@dataclass(frozen=True)
class DashboardModules:
    st: Any
    pd: Any
    theme: Any


@dataclass(frozen=True)
class DashboardFilters:
    selection: WindowFilters
    issue_input: int | None

    @property
    def window(self) -> windows.DateWindow:
        """Report the half-open window the selection spans."""
        return windows.DateWindow(start=self.selection.start, end=self.selection.end)

    @property
    def days(self) -> int:
        """Report the window's span in whole days, never fewer than one."""
        return max((self.window.end - self.window.start).days, 1)


@dataclass(frozen=True)
class DashboardControls:
    filters: DashboardFilters
    topbar_slot: Any
    meta_slot: Any
    timezone_offset: int


@dataclass(frozen=True)
class DashboardPage:
    extent: DataExtent
    controls: DashboardControls
    reads: read_plan.DashboardReadPlan


@dataclass(frozen=True)
class DashboardKpis:
    tiles: Sequence[dict[str, Any]]
    resolved: int
    rejected: int


@dataclass(frozen=True)
class LoadedDashboard:
    read_results: dict[str, Any]
    kpis: DashboardKpis


@dataclass(frozen=True)
class ReliabilityPanelData:
    """What the reliability card is drawn from, named rather than passed positionally.

    `repos` and `throughput` are both `Sequence[Any]`, so no type would catch the two swapped.
    """

    repos: Sequence[Any]
    summary: Summary
    throughput: Sequence[Any]
    window: windows.DateWindow
    resolved: int
    rejected: int
