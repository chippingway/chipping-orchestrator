# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The record a mid-implementation edit's resume freezes for the disposition that finishes it."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from orchestrator.agents.models import AgentResult
from orchestrator.config import models as _config_models
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import messages as _messages, report_redelivery as _report_redelivery
from orchestrator.workflow.engine.delivery_records import PromptDeliverySnapshot


@dataclass(frozen=True)
class _ImplementingDriftRun:
    worktree: Path
    agent_result: AgentResult
    before_sha: str | None
    paused: bool
    committed: bool
    # The record of what this resume's prompt actually quoted, which is what
    # the disposition settles (`prompt_context._delivered_thread`).
    delivery: PromptDeliverySnapshot

    @classmethod
    def finished(
        cls,
        before_sha: str | None,
        resumed: tuple[Path, AgentResult, bool],
        delivery: PromptDeliverySnapshot,
        captured: str = "",
    ) -> _ImplementingDriftRun:
        """One finished resume, told from the head it started on.

        `captured` is the head the run's own capture names, which answers in
        place of reading the checkout again (`captured_report.pending_source`
        says why): without it, a report the capture holds could go down the
        question's road.
        """
        worktree, agent_result, paused = resumed
        after_sha = captured or _verification_probes._head_sha(worktree)
        return cls(
            worktree=worktree,
            agent_result=agent_result,
            before_sha=before_sha,
            paused=paused,
            committed=bool(after_sha) and after_sha != before_sha,
            delivery=delivery,
        )

    def publishes(
        self,
        spec: _config_models.RepoSpec,
        state: PinnedState,
    ) -> bool | None:
        """Whether the run has work to publish; None where the branch an owed report rides would not count.

        False for a run that left a tool step unfinished, and otherwise True on
        `committed` alone. Any other run is `report_redelivery.redelivers_an_owed_report`'s
        to answer.
        """
        if self.agent_result.unfinished_steps:
            return False
        return self.committed or _report_redelivery.redelivers_an_owed_report(
            spec, state, self.agent_result, self.worktree, unread=None,
        )

    def ack_reason(self) -> str | None:
        if self.agent_result.unfinished_steps:
            return None
        return _messages._drift_ack_reason(
            self.agent_result.last_message or "",
        )
