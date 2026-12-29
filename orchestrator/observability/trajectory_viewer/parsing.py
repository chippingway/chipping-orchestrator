# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one decoded JSONL object is read back as, and what it is not.

An object is only a run when it carries this viewer's event; any other reads as none.

A step or a turn that cannot be read is dropped instead of raising, so a
hand-edited entry costs its own row rather than the whole run.

How a record's cost, counters, and process identity are read is in the
"Trajectory viewer" section behind `docs/observability.md#trajectory-sink-trajectory_log_path`.
"""

from __future__ import annotations

from typing import Any

from orchestrator.observability.analytics import invocation_identity
from orchestrator.observability.trajectory_viewer import coercion, constants
from orchestrator.observability.trajectory_viewer.models import (
    RunUsageView,
    TimelineEntry,
    TurnUsageView,
)
from orchestrator.observability.trajectory_viewer.runs import TrajectoryRun
from orchestrator.observability.usage import (
    cost_evidence as usage_cost,
    protocol,
    token_evidence as usage_tokens,
)


def parse_step(raw_step: Any) -> TimelineEntry | None:
    if not isinstance(raw_step, dict):
        return None
    kind = coercion.coerce_str(raw_step.get("kind"))
    if not kind:
        return None
    return TimelineEntry(
        kind=kind,
        name=coercion.coerce_str(raw_step.get("name")),
        tool_id=coercion.coerce_str(raw_step.get("tool_id")),
        entry_content=coercion.coerce_str(raw_step.get("content")),
        turn=coercion.coerce_int(raw_step.get("turn")),
    )


def parse_run_usage(raw_usage: Any) -> RunUsageView | None:
    if not isinstance(raw_usage, dict):
        return None
    return RunUsageView(
        models=coercion.coerce_str_tuple(raw_usage.get("models")),
        turns=coercion.coerce_int(raw_usage.get("turns")),
        input_tokens=_recorded_count(raw_usage, protocol.INPUT_TOKENS),
        output_tokens=_recorded_count(raw_usage, protocol.OUTPUT_TOKENS),
        cached_tokens=_recorded_count(raw_usage, protocol.CACHED_TOKENS),
        cache_read_tokens=_recorded_count(raw_usage, protocol.CACHE_READ_TOKENS),
        cache_write_tokens=_recorded_count(raw_usage, protocol.CACHE_WRITE_TOKENS),
        cost_evidence=usage_cost.recorded_cost(raw_usage),
        token_evidence=usage_tokens.recorded_tokens(raw_usage),
    )


def parse_turn(raw_turn: Any) -> TurnUsageView | None:
    if not isinstance(raw_turn, dict):
        return None
    return TurnUsageView(
        turn=coercion.coerce_int(raw_turn.get("turn")),
        model=coercion.coerce_str(raw_turn.get("model")),
        input_tokens=_recorded_count(raw_turn, protocol.INPUT_TOKENS),
        output_tokens=_recorded_count(raw_turn, protocol.OUTPUT_TOKENS),
        cache_read_tokens=_recorded_count(raw_turn, protocol.CACHE_READ_TOKENS),
        cache_write_tokens=_recorded_count(raw_turn, protocol.CACHE_WRITE_TOKENS),
        cost_evidence=usage_cost.recorded_cost(raw_turn),
        token_evidence=usage_tokens.recorded_tokens(raw_turn),
    )


def parse_record(record_object: Any, *, sequence: int) -> TrajectoryRun | None:
    if not isinstance(record_object, dict):
        return None
    if record_object.get("event") != constants.TRAJECTORY_EVENT:
        return None
    raw_steps = coercion.as_list(record_object.get("steps"))
    raw_turns = coercion.as_list(record_object.get("turns"))
    steps = tuple(step for step in map(parse_step, raw_steps) if step is not None)
    turns = tuple(turn for turn in map(parse_turn, raw_turns) if turn is not None)
    return TrajectoryRun(
        seq=sequence,
        ts=coercion.coerce_str(record_object.get("ts")),
        repo=coercion.coerce_str(record_object.get("repo")),
        issue=coercion.coerce_int(record_object.get("issue")) or 0,
        stage=coercion.coerce_str(record_object.get("stage")),
        agent_role=coercion.coerce_str(record_object.get("agent_role")),
        backend=coercion.coerce_str(record_object.get("backend")),
        session_id=coercion.coerce_str(record_object.get("session_id")),
        invocation=invocation_identity.recorded_invocation(record_object.get("invocation")),
        review_round=coercion.coerce_int(record_object.get("review_round")),
        retry_count=coercion.coerce_int(record_object.get("retry_count")),
        user_input=coercion.coerce_str(record_object.get("user_input")),
        system_prompt=coercion.coerce_str(record_object.get("system_prompt")),
        output=coercion.coerce_str(record_object.get("output")),
        tools=coercion.coerce_str_tuple(record_object.get("tools")),
        skills_triggered=coercion.coerce_str_tuple(record_object.get("skills_triggered")),
        skills_available=coercion.coerce_str_tuple(record_object.get("skills_available")),
        steps=steps,
        run_usage=parse_run_usage(record_object.get("run_usage")),
        turns=turns,
        truncated=bool(record_object.get("truncated")),
    )


def _recorded_count(raw_usage: dict[str, Any], counter: str) -> int | None:
    count = raw_usage.get(counter)
    return count if usage_tokens.is_count(count) else None
