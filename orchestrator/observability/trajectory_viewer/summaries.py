# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The headline counts a filtered run set is read back as.

An issue is counted once however many runs it took, and a repository is counted only
where a run named one, because a record written without one is not a repository
of its own.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from orchestrator.observability.trajectory_viewer.runs import TrajectoryRun
from orchestrator.observability.usage import cost_evidence as usage_cost

# What an empty fold reads as: nothing ran, so nothing was used.
_NO_RUNS_COST = usage_cost.reduce_costs(())


@dataclass(frozen=True)
class TrajectorySummary:
    """Headline counts for the filtered run set."""

    total_runs: int = 0
    distinct_issues: int = 0
    distinct_repos: int = 0
    total_tool_calls: int = 0
    truncated_runs: int = 0
    total_cost: usage_cost.CostEvidence = _NO_RUNS_COST
    incomplete_cost_runs: int = 0
    unknown_cost_runs: int = 0


def summarize(runs: Sequence[TrajectoryRun]) -> TrajectorySummary:
    """Build headline counts for a filtered run set."""
    costs = tuple(run.cost_evidence for run in runs)
    completeness = [cost.completeness for cost in costs]
    return TrajectorySummary(
        total_runs=len(runs),
        distinct_issues=len({(run.repo, run.issue) for run in runs}),
        distinct_repos=len({run.repo for run in runs if run.repo}),
        total_tool_calls=sum(run.tool_calls for run in runs),
        truncated_runs=sum(1 for run in runs if run.truncated),
        total_cost=usage_cost.reduce_costs(costs),
        incomplete_cost_runs=completeness.count(usage_cost.INCOMPLETE),
        unknown_cost_runs=completeness.count(usage_cost.UNKNOWN),
    )
