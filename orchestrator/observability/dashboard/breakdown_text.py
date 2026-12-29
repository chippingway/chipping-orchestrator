# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one group of a spend breakdown reads as on a bar, and what a panel of them notes beneath it."""
from __future__ import annotations

from collections.abc import Iterable

from orchestrator.observability.analytics.query.cost_cohorts import CostCohort, fold_cohorts
from orchestrator.observability.dashboard import spend_text
from orchestrator.observability.dashboard.formatting import fmt_money

_LINE_SEPARATOR = " · "


def bar_figure(cohort: CostCohort) -> str:
    """The amount drawn past a group's bar, or what stands there where its runs state none."""
    stated = cohort.evidence.total_usd
    if cohort.is_empty or stated is None:
        return spend_text.spend_figure(cohort)
    return fmt_money(stated)


def sub_line(counted: str, cohort: CostCohort) -> str:
    """The line under a group's label: its run count, then its amount's status where it has one."""
    parts = (counted, spend_text.spend_status(cohort))
    return _LINE_SEPARATOR.join(part for part in parts if part)


def role_line(runs: int, role: str, cohort: CostCohort) -> str:
    """One role's line under a label heading several bars: its run count, then its own amount's status."""
    noun = "run" if runs == 1 else "runs"
    return sub_line(f"{runs:,} {role} {noun}", cohort)


def breakdown_note(cohorts: Iterable[CostCohort]) -> str:
    """What every bar of a panel adds up to, worded on one line; empty for a panel with no bar."""
    groups = tuple(cohorts)
    if not groups:
        return ""
    return f"Bars total {spend_text.spend_line(fold_cohorts(groups))}"
