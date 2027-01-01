# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What makes a docs pass one that did not finish, and the record that keeps one from going unseen.

The record, `docs_launched_sha`, is landed BEFORE the launch rather than after
the failure is known, where a write that does not land could lose it. Only
Antigravity runs can fall short here, so no other backend's launch pays the
write. A drop that does not land leaves the record standing, so a pass that
succeeded can be asked about once more.

What leaves it standing, what a standing one earns, and what drops it are in
`docs/state-machine.md#pinned-state` ("Pinned state", under its final-docs handoff).
"""
from __future__ import annotations

import copy
import logging

from orchestrator.agents.models import AgentResult
from orchestrator.github.pinned_state import PinnedState
from orchestrator.settings import agent_backends as _agent_backends
from orchestrator.workflow.engine import pinned_commit as _pinned_commit, pinned_commit_models as _commit_models
from orchestrator.workflow.stages.documenting import (
    models as _models,
    state as _state,
)
from orchestrator.workflow.stages.implementing import session_read as _session_read

log = logging.getLogger("orchestrator.workflow")


def _fell_short(ctx: _models._DocumentingContext, agent_result: AgentResult) -> bool:
    """Whether the run ended short of the success a docs verdict is stamped on, whatever it left.

    An unfinished tool step is one shortfall, a failure record the backend kept
    is another, and under Antigravity a nonzero exit is the third: behind a
    terminal that said it succeeded it leaves no failure record. The recovered
    commit's synthesized result carries none of these, and whether that
    shortcut may publish at all is decided before it is synthesized
    (`_unfinished_pass_owed`).
    """
    if agent_result.unfinished_steps or agent_result.terminal_failure is not None:
        return True
    return _launches_antigravity(ctx) and agent_result.exit_code != 0


def _armed(ctx: _models._DocumentingContext, head: str) -> bool:
    """Land `docs_launched_sha` as `head` ahead of an Antigravity docs launch; whether the launch may be made.

    Any other backend's launch is made unrecorded. A record not known to have
    landed -- refused, unreadable, or sent and never answered -- holds the
    launch; one that landed unanswered can still be found by a later tick.
    """
    if not _launches_antigravity(ctx):
        return True
    return _landed(ctx, head)


def _settle(ctx: _models._DocumentingContext) -> None:
    """Drop `docs_launched_sha` alone, for a launch never made: no process ran that could need it.

    A tick whose state is withheld, as over a quota retirement that would not
    land, writes nothing over the comment, so the record stands for a later tick.
    """
    if ctx.state.withheld or ctx.state.get(_state._LAUNCHED_DOCS_SHA) is None:
        return
    _landed(ctx, None)


def _unfinished_pass_owed(ctx: _models._DocumentingContext) -> bool:
    """Whether a tick that is not answering a park has to take the one a launched pass earned."""
    return ctx.state.get(_state._LAUNCHED_DOCS_SHA) is not None


def _forget(state: PinnedState) -> None:
    """Drop `docs_launched_sha` on `state`, for the write that records what answers for the launch.

    Asked before it is dropped, so an issue that never carried one is not
    given the key to carry a null under.
    """
    if state.get(_state._LAUNCHED_DOCS_SHA) is not None:
        state.set(_state._LAUNCHED_DOCS_SHA, None)


def _launches_antigravity(ctx: _models._DocumentingContext) -> bool:
    """Whether a docs pass runs under Antigravity: by the pinned command, else the configured one."""
    return _session_read._read_dev_session(ctx.state).backend == _agent_backends.AGY


def _landed(ctx: _models._DocumentingContext, head: str | None) -> bool:
    """Commit `docs_launched_sha` alone as `head` over a fresh reading; whether it is known to land.

    Taken onto the tick's state once it lands, so the write the tick goes on
    to make carries the comment's own spelling of it.
    """
    read = _commit_models.PinnedCommit.capture(ctx.state)
    fresh = _pinned_commit.reread(ctx.gh, ctx.issue, read)
    if isinstance(fresh, _commit_models.CommitOutcome):
        outcome = fresh
    else:
        staged = PinnedState(comment_id=fresh.comment_id, state_data=copy.deepcopy(fresh.state_data))
        staged.set(_state._LAUNCHED_DOCS_SHA, head)
        guard = _commit_models.PinnedCommit.capture(fresh, owned=(_state._LAUNCHED_DOCS_SHA,))
        outcome = _pinned_commit.commit(ctx.gh, ctx.issue, guard, staged.state_data)
    if outcome.status is not _commit_models.CommitStatus.COMMITTED:
        log.warning(
            "issue=#%d could not record docs_launched_sha=%r on the pinned comment (%s)",
            ctx.issue.number, head, (outcome.refusal or outcome.status).value,
        )
        return False
    ctx.state.set(_state._LAUNCHED_DOCS_SHA, head)
    _pinned_commit.takes_in(ctx.state, outcome.reading.state_data, (_state._LAUNCHED_DOCS_SHA,))
    return True
