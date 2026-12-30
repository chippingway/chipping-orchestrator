# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Validated pinned fields for the lifetime agent-run ledger.

What each field records, and why the used count is floored by the usage
meter, are in `docs/state-machine.md#pinned-state` ("Pinned state")."""
from __future__ import annotations

from typing import Any

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import run_ledger_models as _run_ledger_models

# The ceiling in force on THIS issue, where the issue carries one of its own.
# Present and readable, it alone decides the ceiling the issue is held to: a
# per-issue allowance is a decision somebody took about this issue, and
# re-reading the global where the allowance is spent would make that decision
# worth whatever the global had become since.
AGENT_RUN_ALLOWANCE = "agent_run_allowance"

# How many agent runs this issue has spent in its whole life, across every
# role, every stage, and every cycle it has walked.
AGENT_RUNS_USED = "agent_runs_used"

# How far the launch the latest of those charges was taken for got.
AGENT_RUN_RESERVATION = "agent_run_reservation"

# Which launch that is: the fingerprint its reader derives from the request. A
# phase alone says a charge is standing and not what it is standing for, and a
# charge nothing can identify is one any launch could claim.
AGENT_RUN_FINGERPRINT = "agent_run_fingerprint"

# The count the last launch owed exactly once was owed at, written with that
# launch's start and by nothing else. Absent where no
# such launch has started.
AGENT_RUN_OWED_STARTED = "agent_run_owed_started"

# The count of the owed launch whose confirmed session failure still owes a fresh start.
AGENT_RUN_OWED_REPLACEMENT = "agent_run_owed_replacement"

OWED_START_FIELDS = frozenset((AGENT_RUN_OWED_STARTED, AGENT_RUN_OWED_REPLACEMENT))


def _allowance_in_force(state: PinnedState) -> int:
    """The ceiling this issue is actually held to.

    The issue's own where it carries a readable one, and the configured
    setting everywhere else. A field that is not a real, non-negative whole
    number is not an allowance somebody decided, and reading it as one would hold
    the issue to a number nothing wrote.
    """
    allowance = _counted(state.get(AGENT_RUN_ALLOWANCE))
    if allowance is None:
        return config.MAX_AGENT_RUNS_PER_ISSUE
    return allowance


def _runs_used(state: PinnedState) -> int:
    """How many agent runs this issue has spent, over both meters: the larger of the two.

    A field that is not a real, non-negative whole number counts as nothing
    rather than raising: a damaged meter must not strand an issue behind a
    crash on every dispatch, and the other meter is still there to answer.
    """
    meters = (
        _counted(state.get(AGENT_RUNS_USED)),
        _counted(state.get(_pinned_keys.ISSUE_AGENT_RUNS)),
    )
    return max(
        (count for count in meters if count is not None), default=0,
    )


def _runs_used_strictly(state: PinnedState) -> int | None:
    """How many agent runs this issue has spent; None where this ledger's count or the usage meter cannot be read.

    `_runs_used` answers a damaged count of this ledger's own from the usage
    meter, which is only a floor of what was spent, so it is no answer for a
    reader that has to bound every charge taken. This one takes the ledger's
    own count, which has to read, beside the meter, which may be absent but not
    unreadable, and answers the larger of the two.
    """
    charged = _counted(state.get(AGENT_RUNS_USED))
    metered = _counted(state.get(_pinned_keys.ISSUE_AGENT_RUNS, 0))
    if charged is None or metered is None:
        return None
    return max(charged, metered)


def _reservation(state: PinnedState) -> _run_ledger_models.RunPhase | None:
    """The phase of the launch the latest charge was taken for, if it names a known one.

    Anything else reads as no reservation at all. What that costs is a
    launch nobody can account for; what reading an unknown phase as a live one
    would cost is a reader acting on a claim it cannot interpret.
    """
    try:
        return _run_ledger_models.RunPhase(state.get(AGENT_RUN_RESERVATION))
    except ValueError:
        return None


def _owed_started(state: PinnedState) -> int | None:
    """The count the last launch owed exactly once was owed at, or None unless a real whole count records it."""
    return _counted(state.get(AGENT_RUN_OWED_STARTED))


def _fingerprint(state: PinnedState) -> str | None:
    """The launch the latest charge was taken for, or None unless a non-empty string names one."""
    recorded = state.get(AGENT_RUN_FINGERPRINT)
    if not isinstance(recorded, str) or not recorded:
        return None
    return recorded


def _counted(raw: Any) -> int | None:
    """One counted field, or None unless it is a real whole count.

    Zero is a real answer -- an unlimited allowance, an issue that has spent
    nothing -- so absence is reported as None rather than as zero, leaving each
    caller to say what its own missing field means. `bool` is refused
    explicitly, since it is an `int` in this language and a `true` would
    otherwise count as one run.
    """
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        return None
    return raw
