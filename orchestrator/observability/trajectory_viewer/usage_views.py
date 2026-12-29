# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a run's tallies and its money read as, projected off the record.

A run with no summary -- a refused stream's, or a damaged line's -- answers no
model, an unknown cost, and an unknown token total.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from orchestrator.observability.trajectory_viewer.models import TurnUsageView
from orchestrator.observability.usage import cost_evidence as usage_cost

if TYPE_CHECKING:
    from orchestrator.observability.trajectory_viewer.runs import TrajectoryRun


def tool_calls(run: TrajectoryRun) -> int:
    return sum(1 for step in run.steps if step.is_call)


def step_count(run: TrajectoryRun) -> int:
    return len(run.steps)


def model(run: TrajectoryRun) -> str:
    if run.run_usage is None or not run.run_usage.models:
        return ""
    return run.run_usage.models[0]


def cost_evidence(run: TrajectoryRun) -> usage_cost.CostEvidence:
    if run.run_usage is None:
        return usage_cost.recorded_cost({})
    return run.run_usage.cost_evidence


def total_tokens(run: TrajectoryRun) -> int | None:
    if run.run_usage is None:
        return None
    return run.run_usage.total_tokens


def usage_for_turn(
    run: TrajectoryRun,
    turn: int | None,
) -> TurnUsageView | None:
    if turn is None:
        return None
    return run._turn_map.get(turn)
