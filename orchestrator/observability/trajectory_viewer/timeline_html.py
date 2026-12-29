# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The header one timeline entry is read by, and where a usage strip belongs.

A kind this viewer has no wording for still renders: it falls back to the tool-result
styling and prints the kind verbatim, because a record written by a newer sink
is worth reading unlabelled rather than losing its step.
"""

from __future__ import annotations

import html
from collections.abc import Mapping
from types import MappingProxyType

from orchestrator.observability.trajectory_viewer import constants
from orchestrator.observability.trajectory_viewer.models import (
    TimelineEntry,
    TurnUsageView,
)
from orchestrator.observability.trajectory_viewer.runs import TrajectoryRun

TimelineUsagePair = tuple[TurnUsageView | None, TimelineEntry]
BADGE_BY_KIND: Mapping[str, tuple[str, str]] = MappingProxyType(
    {
        constants.TIMELINE_PROMPT: ("prompt", "prompt"),
        constants.TIMELINE_OUTPUT: ("output", "final output"),
        "tool_call": ("call", "tool call"),
        "tool_result": ("result", "tool result"),
        "assistant_message": ("assistant", "assistant"),
        "user_message": ("user", "user turn"),
    }
)


def timeline_entry_html(entry: TimelineEntry, index: int) -> str:
    """Render one typed timeline entry."""
    badge_class, badge_text = BADGE_BY_KIND.get(
        entry.kind,
        ("result", entry.kind or "step"),
    )
    name_html = (
        f'<span class="orch-traj-step-name">{html.escape(entry.name)}</span>'
        if entry.name
        else ""
    )
    identifier_html = (
        f'<span class="orch-traj-step-id">{html.escape(entry.tool_id)}</span>'
        if entry.tool_id
        else ""
    )
    step_number = index + 1
    return (
        '<div class="orch-traj-step">'
        f'<span class="orch-traj-step-idx">{step_number}</span>'
        f'<span class="orch-traj-badge {badge_class}">'
        f"{html.escape(badge_text)}</span>{name_html}{identifier_html}</div>"
    )


def timeline_with_usage(run: TrajectoryRun) -> list[TimelineUsagePair]:
    """Pair each entry that names a turn other than the last one named with that turn's usage, None where the record
    holds none for it, and the rest with None."""
    paired: list[TimelineUsagePair] = []
    previous_turn: int | None = None
    for entry in run.timeline:
        strip = None
        if entry.turn is not None and entry.turn != previous_turn:
            strip = run.usage_for_turn(entry.turn)
            previous_turn = entry.turn
        paired.append((strip, entry))
    return paired
