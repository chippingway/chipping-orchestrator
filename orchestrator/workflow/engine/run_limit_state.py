# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Durable lifetime-limit parks and the exact allowance a notice explains.

`RUN_LIMIT_PARK` declares this park to the shared notice protocol
(`park_notices.py`). What the park records beside its flag, and why a notice is
held to the counts it names, are in `docs/state-machine.md#pinned-state`
("Pinned state")."""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    park_notices as _park_notices,
    run_ledger_values as _run_ledger_values,
    run_limit_values as _run_limit_values,
)
from orchestrator.workflow.engine.park_notice_values import ParkSpec
from orchestrator.workflow.engine.run_ledger_models import AgentRunLedger
from orchestrator.workflow.state import stage_name


def _stage_park(state: PinnedState, ledger: AgentRunLedger) -> bool:
    """Record the park a spent ledger takes, and what it owes a thread, in memory only.

    The park it goes up in front of is recorded as it goes up, and only then;
    why is in the section the module links.

    Returns whether the thread is now owed a sentence. A park already standing
    whose notice has been said owes no other and is not rewritten.

    A park whose sentence was never said keeps that sentence verbatim for as
    long as it is about the reading the ledger still shows, and takes this
    refusal's otherwise.
    """
    if not _park_notices.stands(state, RUN_LIMIT_PARK):
        state.set(
            _run_limit_values.AGENT_RUN_LIMIT_DISPLACED,
            _run_limit_values.DisplacedPark.standing(state).as_record(),
        )
        state.set(_pinned_keys.AWAITING_HUMAN, True)
        state.set(_pinned_keys.PARK_REASON, _run_limit_values.PARK_AGENT_RUN_LIMIT)
        _owe_notice(state, ledger)
        return True
    owed = _owed_notice(state)
    if owed is None:
        return False
    if not owed.explains(ledger):
        _owe_notice(state, ledger)
    return True


def _restore_displaced(state: PinnedState) -> None:
    """Put back the park a grant lifts the run-limit park off of, and forget it.

    A park with nothing recorded comes down to no park at all.
    """
    displaced = _run_limit_values.DisplacedPark.recorded(
        state.state_data.pop(_run_limit_values.AGENT_RUN_LIMIT_DISPLACED, None),
    )
    state.set(_pinned_keys.AWAITING_HUMAN, displaced.awaiting)
    state.set(_pinned_keys.PARK_REASON, displaced.reason)


def _owed_notice(state: PinnedState) -> _run_limit_values.OwedNotice | None:
    """The sentence this park has still to say, and what it is about.

    Anything but a whole record reads as nothing owed. The
    counts are part of that record rather than decoration -- a sentence with
    no reading behind it is one nothing can hold up against the ledger, so it
    is no obligation this owner can honor.
    """
    owed = state.get(_run_limit_values.AGENT_RUN_LIMIT_NOTICE)
    if not isinstance(owed, dict):
        return None
    message = owed.get(_run_limit_values._NOTICE_MESSAGE)
    allowance = _run_ledger_values._counted(owed.get(_run_limit_values._NOTICE_ALLOWANCE))
    spent = _run_ledger_values._counted(owed.get(_run_limit_values._NOTICE_SPENT))
    if not isinstance(message, str) or not message:
        return None
    if allowance is None or spent is None:
        return None
    return _run_limit_values.OwedNotice(message=message, allowance=allowance, spent=spent)


def _owe_notice(state: PinnedState, ledger: AgentRunLedger) -> None:
    """Record this park's sentence, and the reading it was written for."""
    state.set(_run_limit_values.AGENT_RUN_LIMIT_NOTICE, {
        _run_limit_values._NOTICE_MESSAGE: _limit_message(ledger),
        _run_limit_values._NOTICE_ALLOWANCE: ledger.allowance,
        _run_limit_values._NOTICE_SPENT: ledger.used,
    })


def _owed_message(state: PinnedState) -> str | None:
    """The sentence this park has still to say, read off its whole record, or None."""
    owed = _owed_notice(state)
    return None if owed is None else owed.message


def _label_stage(gh: GitHubClient, issue: Issue, state: PinnedState) -> str | None:
    """The stage an agent-run-limit audit record names: the label the issue is wearing."""
    return stage_name(gh.workflow_label(issue))


def _limit_message(ledger: AgentRunLedger) -> str:
    """What the park explains to the humans it stops the issue for.

    Both numbers are quoted because they are the facts the refusal was made
    on, and because the allowance is not always the setting: an issue may
    carry one of its own, and a human reading a ceiling they did not
    configure needs to see the one this issue was actually held to.
    """
    return (
        f"spent this issue's lifetime agent-run allowance "
        f"({ledger.used}/{ledger.allowance} runs); manual intervention "
        f"needed. A lifetime total is spent once, so no window reopens it."
    )


# Bounded, because the launch this park's notice explains is very often a
# resume whose frozen replies sit below the notice, and no agent read those.
RUN_LIMIT_PARK = ParkSpec(
    reason=_run_limit_values.PARK_AGENT_RUN_LIMIT,
    notice_key=_run_limit_values.AGENT_RUN_LIMIT_NOTICE,
    event=_run_limit_values._RUN_LIMIT_EVENT,
    label="agent-run-limit",
    bounded=True,
    message=_owed_message,
    stage=_label_stage,
    phases=_run_limit_values.RunLimitPhase,
)
