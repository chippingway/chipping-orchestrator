# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Agent invocation requests and the stable launch identity charged to an issue."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from orchestrator.agents import models as _agent_models
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    run_budget_models as _run_budget_models,
)


def developer_attempt(state: PinnedState) -> tuple[int | None, int | None]:
    """The review round and the retry count `state` records, which a developer launch over it is charged at."""
    return state.get(_pinned_keys.REVIEW_ROUND, 0), state.get(_pinned_keys.RETRY_COUNT)


@dataclass(frozen=True)
class _AgentRunRequest:
    """Agent invocation plus the audit/analytics context that follows it."""

    agent_role: str
    stage: str
    backend: str
    prompt: str
    cwd: Path
    agent_spec: str | None = None
    resume_session_id: str | None = None
    timeout: int | None = None
    extra_args: tuple[str, ...] = ()
    review_round: int | None = None
    retry_count: int | None = None

    @property
    def fingerprint(self) -> str:
        """What identifies this launch to a charge taken across ticks.

        A digest of what a request IS: the role, the stage, the backend and the
        spec behind it, the session it continues, and the round and the attempt it
        stands at. Why the prompt is left out is in
        `docs/state-machine.md#pinned-state` ("Pinned state"); the worktree is not
        among them either. Two runs of one request carry one fingerprint, so usage
        is never deduplicated on it: a run's usage is accounted under an identity
        minted for its process alone (`invocations.minted`).
        """
        named = (
            self.agent_role,
            self.stage,
            self.backend,
            self.agent_spec,
            self.resume_session_id,
            self.review_round,
            self.retry_count,
        )
        parts = ["" if part is None else str(part) for part in named]
        return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()

    @property
    def launch(self) -> _run_budget_models.AgentRunLaunch:
        """What the circuit charges this request under, and records it as."""
        return _run_budget_models.AgentRunLaunch(
            fingerprint=self.fingerprint,
            stage=self.stage,
            agent_role=self.agent_role,
        )

    @property
    def run_options(self) -> _agent_models.AgentRunOptions:
        """The runner's optional controls: the session it continues, its deadline, and the spec's arguments.

        None of the audit or analytics context rides along -- the runner never
        reads it -- and no environment is added, so the spawn runs under the
        filtered environment every agent gets.
        """
        return _agent_models.AgentRunOptions(
            resume_session_id=self.resume_session_id,
            timeout=self.timeout,
            extra_args=self.extra_args,
        )
