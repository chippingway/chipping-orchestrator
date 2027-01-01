# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a manifest correction's answer is allowed to come to, and the exhaustion that spends its attempt.

The answer goes through every disposition an ordinary decomposer answer does
save one: it earns no correction of its own. A park it reaches is written with
the attempt still pending, exhausted behind it only where that write landed. A
usable manifest is acted on only behind the exhaustion, so a split whose
transaction a crash interrupts is the split recovery's, never an attempt still
pending beside its children.

What each reading of the comment and the issue leaves of the answer, the
attempt, and its notice is in
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing`.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.agents.models import AgentInvocation
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import record_admission as _record_admission
from orchestrator.workflow.stages.decomposition import (
    correction_checkpoint as _checkpoint,
    correction_commits as _commits,
    correction_live as _live,
    correction_notices as _notices,
    correction_records as _records,
    correction_standing as _standing,
    state as _state,
)
from orchestrator.workflow.stages.decomposition.models import _DecomposerRunPlan

log = logging.getLogger("orchestrator.workflow")

# What a live reading answers that puts the attempt it was asked for to `spends`:
# a move of its requirements or saved context, or of the issue's owner.
_SPENDING = frozenset((_live.Live.MOVED, _live.Live.DISOWNED))


def spends(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    attempt: _records.CorrectionAttempt,
    correction: AgentInvocation | None = None,
) -> bool:
    """Exhaust `attempt`, naming `correction` where its launch returned one; whether the record now reads it spent.

    A notice still held for it is dropped behind an exhaustion that settled
    (`discards`), a drop that does not land leaving the answer as it is; an
    exhaustion that did not settle drops nothing.
    """
    spent = _checkpoint.exhaust(gh, issue, state, attempt, correction)
    if not spent.settled:
        log.warning(
            "issue=#%d its manifest correction could not be recorded spent (%s); it stays pending and grants nothing",
            issue.number, getattr(spent.refusal, "value", spent.status.value),
        )
        return False
    discards(gh, issue, state, attempt)
    return True


def discards(
    gh: GitHubClient, issue: Issue, state: PinnedState, attempt: _records.CorrectionAttempt | None = None,
) -> bool:
    """Drop the park notice held for `attempt`, or any where None; whether none such stands.

    A park that landed dropped its notice in its own write, so what is left here is
    a notice whose park never did, which would otherwise sit on the comment through
    every stage behind. The write is strict (`record_admission.strictly_written`). A
    notice held for another attempt than the one named is left as it stands.
    """
    if attempt is None:
        held = state.carries(_state._DECOMPOSER_CORRECTION_NOTICE)
    else:
        held = _notices.owed(state, attempt) is not None
    if not held:
        return True
    state.state_data.pop(_state._DECOMPOSER_CORRECTION_NOTICE, None)
    if _record_admission.strictly_written(gh, issue, state):
        return True
    log.warning("issue=#%d its spent manifest correction's held notice could not be dropped", issue.number)
    return False


def settles_park(
    gh: GitHubClient, issue: Issue, state: PinnedState, reading: _standing.CorrectionReading, parked: _live.Live,
) -> bool:
    """Whether a tick may go on behind the park it owed `reading`'s attempt, that park having answered `parked`.

    A hold, an unread reading, or a withheld state ends the tick with the
    attempt as it stands. Any other answer puts the attempt to `spends` -- an
    exhausted one only has a notice still held for it dropped (`discards`) -- and
    the tick goes on only where that landed, and only on an issue still this
    label's.
    """
    answered = parked is _live.Live.STANDS or parked in _SPENDING
    if not answered or state.withheld:
        return False
    resolve = discards if reading.standing is _standing.Standing.EXHAUSTED else spends
    if not resolve(gh, issue, state, reading.attempt):
        return False
    return parked is not _live.Live.DISOWNED and not state.withheld


def spends_behind_park(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    run_plan: _DecomposerRunPlan,
    given_up: _records.CorrectionAttempt | None = None,
) -> None:
    """Exhaust the attempt a park its caller just wrote stands over, where one does.

    The attempt `run_plan`'s own run answers, naming that run; else
    `given_up`, an attempt armed for the run that granted no launch, naming
    none. A plan answering no attempt, with none given up, spends nothing.
    """
    if run_plan.correction is not None:
        spends(gh, issue, state, run_plan.correction, run_plan.agent_result.invocation)
    elif given_up is not None:
        spends(gh, issue, state, given_up)


def clears(gh: GitHubClient, issue: Issue, state: PinnedState, run_plan: _DecomposerRunPlan) -> bool:
    """Whether the usable manifest `run_plan`'s run answered may be acted on now.

    Every run's but a correction's may. A correction's is held to the issue
    (`correction_live.reads`), to the exhaustion of its attempt (`spends`), and,
    behind that write, to the comment and the issue once more
    (`correction_live.answers`). An issue read moved, closed, or relabelled ahead
    of that write has the exhaustion asked for all the same, and its answer is
    dropped whether or not `spends` records it; one held or unread there asks for
    none.
    """
    attempt = run_plan.correction
    if attempt is None:
        return True
    live = _live.reads(gh, issue, state, attempt.source)
    if live in {_live.Live.HELD, _live.Live.UNREAD}:
        log.info("issue=#%d its corrected manifest reads %s; acting on nothing", issue.number, live.value)
        return False
    spent = spends(gh, issue, state, attempt, run_plan.agent_result.invocation)
    if live in _SPENDING or not spent or state.withheld:
        log.info("issue=#%d its corrected manifest is acted on nothing: it reads %s", issue.number, live.value)
        return False
    behind = _live.answers(gh, issue, state, attempt.source)
    if behind is not _live.Live.STANDS:
        log.info("issue=#%d reads %s behind its correction's exhaustion; acting on nothing", issue.number, behind.value)
    return behind is _live.Live.STANDS


def parks(gh: GitHubClient, issue: Issue, state: PinnedState, run_plan: _DecomposerRunPlan) -> bool:
    """Whether the park `run_plan`'s run reached may be taken on the issue now.

    Every run's may but a correction's, which is held to `correction_live.answers`:
    a move, a close, or a relabel asks for the attempt's exhaustion and parks
    nothing whether or not `spends` records it, and a hold or an unread reading
    parks nothing and asks for none.
    """
    attempt = run_plan.correction
    if attempt is None:
        return True
    _checkpoint.read_back(gh, issue, state)
    live = _live.answers(gh, issue, state, attempt.source)
    if live in _SPENDING:
        spends(gh, issue, state, attempt, run_plan.agent_result.invocation)
    if live is not _live.Live.STANDS or state.withheld:
        log.info("issue=#%d reads %s as its manifest correction returns; parking nothing", issue.number, live.value)
        return False
    return True


def retires(gh: GitHubClient, issue: Issue, state: PinnedState, attempt: _records.CorrectionAttempt) -> bool:
    """Retire a moved `attempt`; whether the tick may go on to the fresh decomposition the move buys.

    A retirement refused for want of evidence may be one whose move is this
    tick's in memory alone -- the drift reset's, say: the tick's state is then
    written (`record_admission.strictly_written`), and the retirement asked again
    over it. Only a retirement that settled, any notice held for it dropped, lets
    the tick go on.
    """
    retired = _checkpoint.retire(gh, issue, state, attempt)
    if retired.refusal is _commits.CorrectionRefusal.NO_EVIDENCE and _record_admission.strictly_written(
        gh, issue, state,
    ):
        retired = _checkpoint.retire(gh, issue, state, attempt)
    if not retired.settled:
        log.warning(
            "issue=#%d its moved manifest correction could not be retired (%s); holding the tick",
            issue.number, getattr(retired.refusal, "value", retired.status.value),
        )
        return False
    return discards(gh, issue, state, attempt) and not state.withheld
