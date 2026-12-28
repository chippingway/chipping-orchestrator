# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Analytics recording owners: the append side of the analytics sink -- the
event families a producer appends, the typed requests a recorder is handed,
and the usage, skill, and catalog steps a finished agent run is summarized by
before its record is written. It publishes the seven recorders a producer
calls (``__all__``): the envelope builder, the append beneath them, and one
each for a stage entered, a stage evaluated, a human park, a skill catalog
scan, and a finished agent run, each the object its owner defines, bound at
import; everything else is reached on its owner.
"""
from orchestrator.observability.analytics.recording import agent_exit as _agent_exit, events as _events

__all__ = (
    "append_record",
    "build_record",
    "record_agent_exit",
    "record_park_awaiting_human",
    "record_repo_skill_catalog",
    "record_stage_enter",
    "record_stage_evaluation",
)

append_record = _events.append_record
build_record = _events.build_record
record_agent_exit = _agent_exit.record_agent_exit
record_park_awaiting_human = _events.record_park_awaiting_human
record_repo_skill_catalog = _events.record_repo_skill_catalog
record_stage_enter = _events.record_stage_enter
record_stage_evaluation = _events.record_stage_evaluation
