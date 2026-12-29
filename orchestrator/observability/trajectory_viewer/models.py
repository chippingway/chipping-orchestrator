# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The immutable pieces one trajectory record is read back as.

An entry's body is built as ``entry_content`` and read back as ``content``, the spelling the
sink writes a step's body under, for the reason `usage.trajectory_models.TrajectoryStep` gives.
"""

from __future__ import annotations

from dataclasses import dataclass

from orchestrator.observability.trajectory_viewer import constants
from orchestrator.observability.usage import (
    cost_evidence as usage_cost,
    protocol,
    token_evidence as usage_tokens,
)

CONTENT_FIELD = "content"

# What a view built without evidence reads as: a record that stated none.
_UNSTATED_COST = usage_cost.CostEvidence(usage_cost.UNKNOWN)
_TURN_COUNTERS = (
    protocol.INPUT_TOKENS,
    protocol.OUTPUT_TOKENS,
    protocol.CACHE_READ_TOKENS,
    protocol.CACHE_WRITE_TOKENS,
)
_UNSTATED_TURN_TOKENS = usage_tokens.TokenEvidence(_TURN_COUNTERS, usage_tokens.UNKNOWN)
_UNSTATED_RUN_TOKENS = usage_tokens.TokenEvidence(usage_tokens.COUNTERS, usage_tokens.UNKNOWN)


def public_entry_content(entry: TimelineEntry) -> str:
    """Return an entry's body through its public `content` name."""
    return entry.entry_content


@dataclass(frozen=True)
class TimelineEntry:
    """One normalized step, or the prompt or output a timeline brackets the steps with."""

    kind: str
    name: str = ""
    tool_id: str = ""
    entry_content: str = ""
    turn: int | None = None

    @property
    def is_call(self) -> bool:
        return self.kind == "tool_call"

    @property
    def is_output(self) -> bool:
        return self.kind == constants.TIMELINE_OUTPUT


@dataclass(frozen=True)
class TurnUsageView:
    """Per-turn token usage for one Claude assistant turn, and the turn's own estimate."""

    turn: int | None = None
    model: str = ""
    input_tokens: int | None = 0
    output_tokens: int | None = 0
    cache_read_tokens: int | None = 0
    cache_write_tokens: int | None = 0
    cost_evidence: usage_cost.CostEvidence = _UNSTATED_COST
    token_evidence: usage_tokens.TokenEvidence = _UNSTATED_TURN_TOKENS

    @property
    def token_counts(self) -> dict[str, int | None]:
        return {
            protocol.INPUT_TOKENS: self.input_tokens,
            protocol.OUTPUT_TOKENS: self.output_tokens,
            protocol.CACHE_READ_TOKENS: self.cache_read_tokens,
            protocol.CACHE_WRITE_TOKENS: self.cache_write_tokens,
        }

    @property
    def total_tokens(self) -> int | None:
        return self.token_evidence.total(self.token_counts)


@dataclass(frozen=True)
class RunUsageView:
    """Run-level usage summary stored on a trajectory record, and the run's own cost."""

    models: tuple[str, ...] = ()
    turns: int | None = None
    input_tokens: int | None = 0
    output_tokens: int | None = 0
    cached_tokens: int | None = 0
    cache_read_tokens: int | None = 0
    cache_write_tokens: int | None = 0
    cost_evidence: usage_cost.CostEvidence = _UNSTATED_COST
    token_evidence: usage_tokens.TokenEvidence = _UNSTATED_RUN_TOKENS

    @property
    def token_counts(self) -> dict[str, int | None]:
        return {
            protocol.INPUT_TOKENS: self.input_tokens,
            protocol.OUTPUT_TOKENS: self.output_tokens,
            protocol.CACHED_TOKENS: self.cached_tokens,
            protocol.CACHE_READ_TOKENS: self.cache_read_tokens,
            protocol.CACHE_WRITE_TOKENS: self.cache_write_tokens,
        }

    @property
    def total_tokens(self) -> int | None:
        return self.token_evidence.total(self.token_counts)


setattr(TimelineEntry, CONTENT_FIELD, property(public_entry_content))
