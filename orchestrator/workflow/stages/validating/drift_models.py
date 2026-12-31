# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The record a body-edit resume freezes for the helper that finishes it.

`_ValidatingDriftRun` carries what the finishing helper cannot read back for
itself. `worktree` is the checkout the resume actually ran in, which
need not be the one the route located before the spawn. `agent_result` is the
run the outcome is read from. `before_sha` is the HEAD taken ahead of the
agent (`implementing/models` says what for). `paused` is the resume's own answer
that it came back held (`implementing/resume._resume_dev_with_text`). `delivery` is
the record of what that resume's prompt quoted of the issue thread. What the
settlement takes from it, and why the thread is not read again for it, are in
`docs/state-machine.md#user-content-drift-detection`.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from orchestrator.agents.models import AgentResult
from orchestrator.workflow.engine.delivery_records import PromptDeliverySnapshot
from orchestrator.workflow.stages.implementing.late_gate_models import _Spends


@dataclass(frozen=True)
class _ValidatingDriftRun:
    worktree: Path
    agent_result: AgentResult
    before_sha: str
    paused: bool
    delivery: PromptDeliverySnapshot
    # The round a publication this run makes lands on, where its caller
    # froze one: the recovery of a reply read as the rest of a drift resume,
    # whose publication spends what its park owes. None is the body edit's own
    # next round, read as the run is finished.
    spends: _Spends | None = None
