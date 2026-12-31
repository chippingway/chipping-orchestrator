# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The frozen records one implementing tick hands between its owners.

`_PreparedDevRun` carries `before_sha` -- the pre-agent HEAD -- from whoever started the run to whoever disposes
it, for the reason in `docs/state-machine.md#_handle_implementing-label-workflowimplementing`. `_DevResumePlan`
freezes the locked session (`engine/locked_session.LockedSession`: spec, backend, args, and session id) together
with the fresh-spawn decision, so a resume cannot half-rotate a session.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from orchestrator.agents.models import AgentResult
from orchestrator.workflow.engine.delivery_records import PromptDeliverySnapshot
from orchestrator.workflow.engine.locked_session import LockedSession

# What one fresh spawn answers with: the run, whether the tick is held behind
# it, and the record of the conversation its prompt quoted.
_SpawnedRun = tuple[AgentResult, bool, PromptDeliverySnapshot]


@dataclass(frozen=True)
class _PreparedDevRun:
    agent_result: AgentResult
    before_sha: str | None
    paused: bool
    worktree: Path
    # True when no agent ran and the result was synthesized from commits the
    # worktree already held. The disposition cannot infer this from the tree:
    # a recovered run's HEAD did not move on this tick, which looks exactly
    # like a live run that answered without committing.
    recovered: bool = False
    # What a FRESH spawn's prompt quoted of the issue thread, for the road
    # that has something to settle against it. None everywhere else: a resume
    # settles the frozen batch it was given, and a recovered publication
    # quoted nobody.
    delivery: PromptDeliverySnapshot | None = None

    @classmethod
    def from_spawn(
        cls, spawned: _SpawnedRun, before_sha: str | None, worktree: Path,
    ) -> _PreparedDevRun:
        """One fresh spawn's result, hold decision, and delivered prompt."""
        agent_result, paused, delivery = spawned
        return cls(
            agent_result, before_sha, paused, worktree, delivery=delivery,
        )


@dataclass(frozen=True)
class _AgentWork:
    agent_result: AgentResult
    worktree: Path


@dataclass(frozen=True)
class _RecoveredWork(_AgentWork):
    """Committed work a RECOVERY is reconciling, not a run's fresh output.

    A distinct type rather than a flag beside the worktree, because it is a
    claim about the TICK rather than about the checkout -- and the checkout
    cannot say it. No developer ran on the paths that build one: they answer a
    reading a previous tick recorded, so a head that has moved is not fresh
    output to be measured in the recorded candidate's place, and the
    `DECOMPOSE` bypass would be answering a question the gate already asked.

    `candidate_sha` is the commit the recovery PROVED the checkout on before
    it built this; why it travels is in `docs/state-machine.md#pinned-state`
    ("Pinned state", under its HITL park). Empty where the caller
    proved nothing, which leaves the head this gate reads as the whole of the
    answer.
    """

    candidate_sha: str = ""


@dataclass(frozen=True)
class _ApprovedWork(_AgentWork):
    """A committed candidate the size gate let through, and which commit it is.

    Why the push is named against the commit rather than `HEAD` is
    `docs/workflow.md#the-size-gate-and-the-late-adjudication` ("The size gate
    a committed candidate passes"). `candidate_sha` is empty where
    the GATE proved nothing, which is a candidate the switch kept out of it --
    and there the publication resolves the checkout's own head instead, so
    what goes out is still named against one commit.
    """

    candidate_sha: str = ""
    # `_GateVerdict.delivered_pr`; 0 leaves the record's own `pr_number` to be re-read.
    delivered_pr: int = 0


@dataclass(frozen=True)
class _PRWork(_AgentWork):
    branch: str
    # `_ApprovedWork.delivered_pr`; 0 leaves the pull request to a lookup by branch.
    delivered_pr: int = 0
    # The commit the push named, which the pull request has to stand on still as the bookkeeping records it:
    # `docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
    delivered_sha: str = ""


@dataclass(frozen=True)
class _DevResumePlan:
    session: LockedSession
    fresh_spawn: bool
    resume_count: int
