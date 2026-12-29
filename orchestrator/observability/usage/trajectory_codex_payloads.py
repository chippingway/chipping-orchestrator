# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Codex frame payloads and their ordered trajectory steps."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from orchestrator.observability.usage.trajectory_models import TrajectoryStep

ASSISTANT_MESSAGE = "assistant_message"
TOOL_CALL = "tool_call"
TOOL_RESULT = "tool_result"
UNSUPPORTED_ITEM = "unsupported_item"

MISSING = object()


@dataclass
class CodexItemPayloads:
    """The step family one item belongs to and the payloads it carries.

    `MISSING` marks a field a frame contributes nothing to: the builder
    merges frame by frame and only overwrites what a frame contributed, so a
    frame contributing nothing to a field leaves
    the value already recorded standing, unless it replaces an unsupported
    item's placeholder whole.
    """

    kind: str
    name: str = ""
    call_payload: Any = MISSING
    result_payload: Any = MISSING
    keeps_first_call: bool = False

    def contributes_call(self, recorded_call: Any) -> bool:
        """Whether this frame's invocation replaces the one already recorded.

        An item codex republishes whole on every frame -- a plan, rewritten as
        it is worked through -- is invoked once, by the first frame that
        carries it, so a later one can revise the outcome but not the call. Every other
        item is named by whichever frame filled the field last.
        """
        if self.call_payload is MISSING:
            return False
        return not (self.keeps_first_call and recorded_call is not MISSING)

    def steps(self, tool_id: str) -> tuple[TrajectoryStep, ...]:
        """Order what this item accumulated into the steps it contributes."""
        if self.kind == ASSISTANT_MESSAGE:
            if self.call_payload is MISSING:
                return ()
            return (
                TrajectoryStep(
                    kind=ASSISTANT_MESSAGE,
                    step_payload=self.call_payload,
                ),
            )
        if self.kind == UNSUPPORTED_ITEM:
            return (
                TrajectoryStep(
                    kind=UNSUPPORTED_ITEM,
                    name=self.name,
                    tool_id=tool_id,
                    step_payload=self.call_payload,
                ),
            )
        return self._tool_steps(tool_id)

    def _tool_steps(self, tool_id: str) -> tuple[TrajectoryStep, ...]:
        tool_steps: list[TrajectoryStep] = []
        if self.call_payload is not MISSING:
            tool_steps.append(
                TrajectoryStep(
                    kind=TOOL_CALL,
                    name=self.name,
                    tool_id=tool_id,
                    step_payload=self.call_payload,
                ),
            )
        if self.result_payload is not MISSING:
            tool_steps.append(
                TrajectoryStep(
                    kind=TOOL_RESULT,
                    tool_id=tool_id,
                    step_payload=self.result_payload,
                ),
            )
        return tuple(tool_steps)
