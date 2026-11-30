# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read, reserve, start, and settle the lifetime agent-run ledger in pinned state.

Validated values and the immutable snapshot have sibling owners. Mutations keep
the used count monotonic, and settlement clears only the standing reservation.
PROJECTED_KEYS names the allowance and count that issue-state projection keeps."""
from __future__ import annotations

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    run_ledger_models as _run_ledger_models,
    run_ledger_values as _run_ledger_values,
)

# What an issue-state projection keeps of this ledger. The allowance and the
# spend are facts about the ISSUE -- what it may have, and what it has already
# taken -- so they outlive any one attempt on it, and a projection that
# dropped them would hand a restarted issue a fresh lifetime. The reservation
# is not one of those facts: it describes a launch, and a projection rebuilds
# an issue that has none.
PROJECTED_KEYS = (_run_ledger_values.AGENT_RUN_ALLOWANCE, _run_ledger_values.AGENT_RUNS_USED)


def _read_ledger(state: PinnedState) -> _run_ledger_models.AgentRunLedger:
    """This issue's allowance, what it has spent, and the launch in flight."""
    return _run_ledger_models.AgentRunLedger(
        configured=config.MAX_AGENT_RUNS_PER_ISSUE,
        allowance=_run_ledger_values._allowance_in_force(state),
        used=_run_ledger_values._runs_used(state),
        reservation=_run_ledger_values._reservation(state),
        fingerprint=_run_ledger_values._fingerprint(state),
    )


def replacement_owed(state: PinnedState, owed_at: int | None) -> bool:
    """Whether this handoff is waiting for its fresh developer session."""
    replacement = _run_ledger_values._counted(state.get(_run_ledger_values.AGENT_RUN_OWED_REPLACEMENT))
    return owed_at is not None and replacement == owed_at


def owed_start_stands(state: PinnedState, owed_at: int | None) -> bool:
    """Whether the recorded start satisfies this handoff, including a replacement for a known session failure."""
    if owed_at is None or _run_ledger_values._owed_started(state) != owed_at:
        return False
    return not replacement_owed(state, owed_at)


def _reserve_run(state: PinnedState, fingerprint: str) -> _run_ledger_models.AgentRunLedger:
    """Charge one run to this issue and record the launch it was charged for.

    In memory only, like every other field a tick stages: what makes the
    charge durable is the caller's own write, which keeps the count and the
    launch it was taken for in one write rather than two.

    The charge lands ahead of the spawn on purpose. Charged behind it, a run
    that crashed, timed out, or was killed mid-flight is a run the issue spent
    and the ledger never saw -- and those are exactly the runs a lifetime
    ceiling exists to stop an issue repeating.
    """
    state.set(_run_ledger_values.AGENT_RUNS_USED, _run_ledger_values._runs_used(state) + 1)
    state.set(_run_ledger_values.AGENT_RUN_RESERVATION, _run_ledger_models.RunPhase.RESERVED)
    state.set(_run_ledger_values.AGENT_RUN_FINGERPRINT, fingerprint)
    return _read_ledger(state)


def _start_reserved_run(state: PinnedState, owed_at: int | None = None) -> bool:
    """Move a standing reservation to the phase a launch that ran is in.

    Returns whether there was one to move. An issue holding no reservation is
    not given one here: the charge is what a reservation stands for, and one
    minted at the spawn would be a launch nothing paid for. A launch owed
    exactly once records the count it was owed at, `owed_at`, in this same
    staging (`run_ledger_values.AGENT_RUN_OWED_STARTED`), so its start is told
    apart from any other road's charge -- and a caller reserving room for that
    start measures it through this writer.
    """
    if _run_ledger_values._reservation(state) is None:
        return False
    state.set(_run_ledger_values.AGENT_RUN_RESERVATION, _run_ledger_models.RunPhase.STARTED)
    if owed_at is not None:
        state.set(_run_ledger_values.AGENT_RUN_OWED_STARTED, owed_at)
        state.state_data.pop(_run_ledger_values.AGENT_RUN_OWED_REPLACEMENT, None)
    return True


def _settle_run(state: PinnedState) -> None:
    """Drop the reservation a finished launch held.

    The charge is untouched, which is the whole point of settling rather than
    releasing: the run happened, the issue paid for it, and what ends is only
    the claim that a launch is outstanding.

    The launch it named goes with it. A fingerprint left behind names a claim
    nothing stands behind, and the pair is only ever read together.
    """
    state.state_data.pop(_run_ledger_values.AGENT_RUN_RESERVATION, None)
    state.state_data.pop(_run_ledger_values.AGENT_RUN_FINGERPRINT, None)
