# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Agent invocation requests and the stable launch identity charged to an issue.

The fingerprint describes the requested logical round. The budget reservation
uses it to recognize a paid launch across a crash before process invocation.
It is the same for every attempt at that round, so it is no accounting key: each
process a request starts is identified on its own (`invocations`)."""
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

        Stable is the whole requirement. A charge recorded by a tick that then
        died is only worth reusing if the launch coming back can be recognized
        as the one that took it, so the digest is taken over what a request IS
        -- the role, the stage, the backend and the spec behind it, the
        session it continues, the round and the attempt it stands at.

        The prompt is deliberately not among them, and neither is the worktree
        it runs in. A prompt is rebuilt every tick out of an issue body, a
        thread, and a repository catalog that all move underneath it, so a
        digest counting it would call every launch a new one and no crash
        window would ever be recognized. What is left is what a human reading
        the pinned state would name the launch by anyway.

        Which is also why it names no process. Two runs of one request -- a
        round asked again, a retry at the same count -- carry one fingerprint,
        so usage is never deduplicated on it: every process is accounted under
        the identity minted when it is started (`invocations.minted`).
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
        """What the circuit charges this request under, and records it as.

        The fingerprint identifies the launch to a charge taken across ticks;
        the stage and the role are what the budget record is read BY, and they
        are the literals the `agent_spawn` pair below already carries, so the
        charge and the spawn cannot name different work.
        """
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
