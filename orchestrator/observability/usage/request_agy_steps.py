# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One Antigravity step folded from the `step_update` frames its collector hands it, and the usage it settled.

The CLI reports a step over as many frames as it takes and repeats a completed one, and a frame may carry only some
of a step's fields. A step is therefore folded field by field: what a frame leaves out stays as an earlier one
supplied it.
How completed, later, and unconfirmed frames settle a counter is in the "Request usage observations" section behind
`docs/observability.md#usage-parser-orchestratorobservabilityusage`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import Decimal
from types import MappingProxyType
from typing import Any, NamedTuple

from orchestrator.observability.usage import (
    agy_events,
    protocol,
    request_models,
    request_normalization as normalization,
)
from orchestrator.observability.usage.request_normalization import Reading
from orchestrator.observability.usage.request_scan import Metadata

# The counters a step's usage block is read for, each under the provider-neutral counter it normalizes as.
COUNTERS = MappingProxyType({
    protocol.INPUT_TOKENS: normalization.INPUT,
    protocol.OUTPUT_TOKENS: normalization.OUTPUT,
    "thinking_tokens": normalization.REASONING,
    protocol.CACHE_READ_TOKENS: normalization.CACHE_READ,
    "total_tokens": normalization.SOURCE_TOTAL,
})
# Steps that are generations, whose completion without usage is usage the stream did not report.
GENERATIONS = frozenset(("agent_response", "checkpoint"))
SETTLED_BY_COMPLETION = "completed-frame"
SETTLED_UNCONFIRMED = "unconfirmed-frame"
SETTLED_IN_PART_UNCONFIRMED = "completed-and-unconfirmed-frames"
SETTLED_AFTER_COMPLETION = "completed-and-later-frames"
# The model an `init` named that this collection refused -- too long to keep, or no string at all. No kept model is
# empty, so it stands for a model that is unknown from that `init` on, never an earlier one or the fallback.
UNKEPT_MODEL = ""
_STEP_TYPE_PATHS = ((agy_events.STEP_TYPE,),)
_DURATION = "duration_seconds"

StepKey = tuple[str | None, int]


class SettledUsage(NamedTuple):
    """The readings one step settled on, the status they have, and the report that settled them."""

    readings: dict[str, Reading]
    status: str
    settlement: str


def source_duration(raw: Any) -> float | None:
    """A frame's reported duration in seconds, where it is a finite, non-negative number a float holds.

    The scan keeps a number spelled with a fraction as the exact `Decimal` it spells, and its sign is judged on that
    exact value, not on the float it is read as, so a negative one too small for a float -- `-1e-400` --
    is refused rather than rounded to a zero; a zero spelled negative is a zero.
    """
    if isinstance(raw, bool) or not isinstance(raw, (int, float, Decimal)):
        return None
    try:
        seconds = float(raw)
    except OverflowError:
        return None
    # Only a finite value has a sign to judge: a NaN, which the scan reads an exponent past any number as, has none.
    if not math.isfinite(seconds) or raw < 0:
        return None
    return abs(seconds)


def usage_readings(frame: dict[str, Any]) -> dict[str, Reading] | None:
    """The counters one frame's usage block reports, by source counter; None where it is absent or no object."""
    usage = frame.get(protocol.USAGE)
    if not isinstance(usage, dict):
        return None
    return {
        counter: Reading.of(usage[counter])
        for counter in COUNTERS
        if usage.get(counter) is not None
    }


def unindexed_gap(frame: dict[str, Any], metadata: Metadata) -> bool:
    """Whether a frame naming no step index may hold a request no step can be folded under.

    Usage on it, readable or not, or a generation's step type, is a request the stream reported without the index a
    request is keyed by, so it is a gap rather than nothing. The step type is read only on a frame with no usage, and
    as metadata, so a malformed one there is a
    gap of its own rather than an error that would cost every other request of the stream.
    """
    if frame.get(protocol.USAGE) is not None:
        return True
    return metadata.text(frame.get(agy_events.STEP_TYPE)) in GENERATIONS


def malformed_usage(payload: dict[str, Any]) -> bool:
    """Whether a payload's non-null usage holds nothing to read: no object, or a nonempty one naming no counter."""
    usage = payload.get(protocol.USAGE)
    if usage is None:
        return False
    if not isinstance(usage, dict):
        return True
    return bool(usage) and not any(counter in usage for counter in COUNTERS)


def raw_counts(readings: dict[str, Reading]) -> dict[str, int]:
    """The counts `Reading.of` kept from a usage block, by source counter, a negative one included."""
    return {
        counter: reading.count
        for counter, reading in readings.items()
        if reading.count is not None
    }


@dataclass
class StepFold:
    """What the frames folded into one step said about it, in stream order.

    `own_model` is the model an `init` of the step's own conversation named, and `process_model` the one the process's
    `init` named, each as in effect when the step's first frame arrived -- `UNKEPT_MODEL` where that `init` named a
    model this collection refused; which of them the step ran on is the conversation attribution's to decide. `kind`
    is the first step type a frame named that this collection kept and `kinds` every one any frame named, `REFUSED` for
    one it refused, so where that is two, which generation the step is stays unknown.
    """

    key: StepKey
    own_model: str | None
    process_model: str | None
    kind: str | None = None
    settled_position: int | None = None
    duration: float | None = None
    tool: bool = False
    final: dict[str, Reading] = field(default_factory=dict)
    early: dict[str, Reading] | None = None
    later: set[str] = field(default_factory=set)
    kinds: set[str] = field(default_factory=set)

    @property
    def settled(self) -> bool:
        return self.settled_position is not None

    @property
    def unsettled_gap(self) -> bool:
        """Whether a step no frame folded into it completed may have spent usage it never settled.

        Any step that reported usage and never completed is one, a tool's included; one that reported none is one
        only where its kind is a generation's and no frame made it a tool, so neither a tool still running in the
        background nor the user's own input is.
        """
        if self.settled:
            return False
        if self.early is not None:
            return True
        return not self.tool and self.kind in GENERATIONS

    @property
    def unreported_gap(self) -> bool:
        """Whether the step is a completed generation whose folded frames carried no counter."""
        if not self.settled or self.kind not in GENERATIONS:
            return False
        return not self.final and self.early is None

    def absorb(self, position: int, frame: dict[str, Any], metadata: Metadata) -> None:
        self.tool = self.tool or agy_events.ToolLifecycle.is_tool_step(frame)
        # A step type this collection refused reads `REFUSED`, which differs from any it kept.
        kind = metadata.first_text(frame, _STEP_TYPE_PATHS)
        self.kind = self.kind or kind or None
        self.kinds.update({kind} - {None})
        readings = usage_readings(frame) or {}
        state = frame.get(agy_events.STATE)
        done = state == agy_events.DONE
        # A frame after completion naming no state adds to the completed report, held to it like a repeated
        # completion; one naming another state is unconfirmed, as it would be before completion.
        if done or (readings and self.settled and state is None):
            self._complete(position, readings, later=not done)
        elif readings:
            self.early = {**(self.early or {}), **readings}
        if done:
            self._timed(frame.get(_DURATION), metadata)

    def usage(self) -> SettledUsage | None:
        """The usage this step settled on, or None where no frame folded into it carried any.

        A counter the completed report holds is conflicting where two of its frames disagree; one only unconfirmed
        frames reported keeps the last one's count, and makes the request provisional.
        """
        early = self.early or {}
        readings = {**early, **self.final}
        if not readings:
            return None
        if not self.final:
            return SettledUsage(readings, request_models.PROVISIONAL, SETTLED_UNCONFIRMED)
        if not early.keys() <= self.final.keys():
            return SettledUsage(readings, request_models.PROVISIONAL, SETTLED_IN_PART_UNCONFIRMED)
        settlement = SETTLED_AFTER_COMPLETION if self.later else SETTLED_BY_COMPLETION
        return SettledUsage(readings, request_models.FINAL, settlement)

    def _complete(self, position: int, readings: dict[str, Reading], *, later: bool) -> None:
        """Fold a completed report into the step: the completing frame's, or one a frame after completion added."""
        if self.settled_position is None:
            self.settled_position = position
        if later:
            self.later.update(counter for counter in readings if counter not in self.final)
        for counter, reading in readings.items():
            if self.final.setdefault(counter, reading) != reading:
                self.final[counter] = Reading(state=normalization.CONFLICTING)

    def _timed(self, raw: Any, metadata: Metadata) -> None:
        """Keep the first duration completed frames report; before it, any other but null is malformed metadata."""
        if self.duration is not None or raw is None:
            return
        self.duration = source_duration(raw)
        metadata.malformed += self.duration is None
