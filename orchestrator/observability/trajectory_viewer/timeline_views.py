# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one ordered sequence a run renders as, and how it is titled and hidden.

The prompt and output brackets are dropped when empty, so a run that
was never answered ends without a trailing blank.

A stepless record is judged on prompt and session id alone: "every step is a Skill call" is vacuously true of no steps,
and a real run that recorded none would otherwise be hidden by a toggle an
operator set to drop test data.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from orchestrator.observability.trajectory_viewer import constants
from orchestrator.observability.trajectory_viewer.models import (
    TimelineEntry,
    TurnUsageView,
)

if TYPE_CHECKING:
    from orchestrator.observability.trajectory_viewer.runs import TrajectoryRun


def timeline(run: TrajectoryRun) -> tuple[TimelineEntry, ...]:
    entries: list[TimelineEntry] = []
    if run.user_input:
        entries.append(
            TimelineEntry(
                kind=constants.TIMELINE_PROMPT,
                entry_content=run.user_input,
            )
        )
    entries.extend(run.steps)
    if run.output:
        entries.append(
            TimelineEntry(
                kind=constants.TIMELINE_OUTPUT,
                entry_content=run.output,
            )
        )
    return tuple(entries)


def is_fixture(run: TrajectoryRun) -> bool:
    if run.user_input.strip().lower() == constants.FIXTURE_PROMPT:
        return True
    if run.session_id.startswith(constants.FIXTURE_SESSION_PREFIX):
        return True
    skill_only = all(
        step.is_call and step.name == constants.FIXTURE_SKILL_TOOL
        for step in run.steps
    )
    return bool(run.steps and skill_only)


def detail_label(run: TrajectoryRun) -> str:
    stage = run.stage or "—"
    role = run.agent_role or "—"
    backend = run.backend or "—"
    round_suffix = "" if run.review_round is None else f" · round {run.review_round}"
    return f"{stage}/{role} · {backend}{round_suffix} · {run.ts}"


def label(run: TrajectoryRun) -> str:
    return f"#{run.issue} {run.repo} · {run.detail_label()}"


def turn_map(run: TrajectoryRun) -> dict[int, TurnUsageView]:
    return {turn_usage.turn: turn_usage for turn_usage in run.turns if turn_usage.turn is not None}
