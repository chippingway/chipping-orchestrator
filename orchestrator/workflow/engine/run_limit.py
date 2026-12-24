# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Persist and report the park a spent lifetime launch allowance requires.

The supplied ledger decides exhaustion. This owner records the park before
its budget event and notice, and says neither where the park's write did not
land -- refused by raising over a record admission refuses, or quietly. The
notice is reconciled against bot-authored delivery on the thread and said
through the shared protocol (`park_notices.py`) over
`run_limit_state.RUN_LIMIT_PARK`, which is also what the dispatcher's hold
replays an owed notice through without granting or spending any additional
run. That park is bounded, so every one of those records the thread read only
through our own identified comments: a refused launch is often a resume whose
frozen replies sit below the notice, and crossing them would spend input no
agent ever read."""
from __future__ import annotations

import logging

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    park_notices as _park_notices,
    run_budget as _run_budget,
    run_budget_models as _run_budget_models,
    run_charge_state as _run_charge_state,
    run_limit_state as _run_limit_state,
    run_limit_values as _run_limit_values,
)
from orchestrator.workflow.engine.park_notice_values import NoticeReading
from orchestrator.workflow.engine.run_ledger_models import AgentRunLedger

log = logging.getLogger("orchestrator.workflow")


def _park_exhausted(
    gh: GitHubClient,
    budget: _run_charge_state.AgentRunBudget,
    state: PinnedState,
    ledger: AgentRunLedger,
    launch: _run_budget_models.AgentRunLaunch,
) -> bool:
    """Stop this issue on its spent ledger, say so once, and answer whether the park stands.

    The whole durable half goes down BEFORE a word of it is said: a notice on
    a thread that no pinned state backs is the worst of both endings -- nothing
    reconciles it, because nothing knows it is owed, and the next tick runs
    the issue again beneath a comment saying it had stopped. The caller's own
    write follows and carries whatever the delivery settled. A park write the
    comment did not take says nothing at all: over a record a human edited
    into one admission refuses since the charge read it, the writer raises
    `pinned_refusal.RecordRefused`, which propagates; a quiet refusal -- a
    state the next reading would refuse -- answers False, so the caller
    carries none of it.

    A park already standing and already explained is re-taken silently, and
    recorded as standing rather than said again: the ledger is re-read on
    every tick that reaches a spawn, so announcing it again would say the same
    sentence to the same thread once a poll until a human arrived.

    The budget stream is told by the tick that TAKES the park, on the write
    that makes it durable, and by no other. A park is met again by every
    launch the issue has left, so a record per meeting would report one ending
    as a stream of them -- and the phase beside it on this owner's own stream
    is already what says a park went on holding. The launch travels into that
    record because it is the work the ceiling stopped, which is the one thing
    a park cannot say about itself: the ledger is spent by every role, so the
    refusal names the role and the stage it was actually taken from.

    The thread is asked before anything is said, so a comment that landed
    under a write that failed is recorded as said rather than repeated -- and
    a thread this tick could not read is said nothing to at all, since the
    sentence it may already carry is exactly the one about to go out. The park
    stands and the notice stays owed, so the next tick reads again.

    `budget` names the issue the park is taken on, and the launch it refuses:
    a strict one (`run_charge_state.OwedLaunch.strict`) lands the park only
    over the reading `state` was decided on, its caller's requests asked
    again right before the edit leaves, and says it only where those and the
    comment still stand behind the notice's thread read
    (`run_charge_state._lands`, `_announces`), so a session pinned meanwhile
    is never written back over or announced over. Every other launch's park
    is written whole.
    """
    issue = budget.issue
    park = _run_limit_state.RUN_LIMIT_PARK
    taken = not _park_notices.stands(state, park)
    if not _run_limit_state._stage_park(state, ledger):
        park.emit(gh, issue, state, _run_limit_values.RunLimitPhase.STANDING)
        return True
    if not _run_charge_state._lands(gh, budget, state):
        log.error(
            "issue=#%d its pinned comment took no record of the park its spent "
            "agent-run allowance owes; saying nothing", issue.number,
        )
        return False
    if taken:
        _run_budget._emit_exhaustion(gh, issue, ledger, launch)
    unsaid = _park_notices.reconcile(gh, issue, state, park) is NoticeReading.UNSAID
    if unsaid and _run_charge_state._announces(gh, budget, state):
        _park_notices.deliver(gh, issue, state, park)
    return True
