# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read, reserve, and start the lifetime agent-run ledger in pinned state.

Mutations are in memory only. They keep the used count monotonic and leave a
started reservation standing until the next charge replaces it. What each
field records is in `docs/state-machine.md#pinned-state` ("Pinned state")."""
from __future__ import annotations

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    run_ledger_models as _run_ledger_models,
    run_ledger_values as _run_ledger_values,
)

# What an issue-state projection keeps of this ledger. The allowance and the
# spend are facts about the ISSUE, while the reservation describes a launch.
PROJECTED_KEYS = (_run_ledger_values.AGENT_RUN_ALLOWANCE, _run_ledger_values.AGENT_RUNS_USED)


def _read_ledger(state: PinnedState) -> _run_ledger_models.AgentRunLedger:
    """This issue's allowance, what it has spent, and the launch its latest charge was taken for."""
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
    """Whether the start recorded for this handoff still answers it: not while its replacement is owed."""
    if owed_at is None or _run_ledger_values._owed_started(state) != owed_at:
        return False
    return not replacement_owed(state, owed_at)


def _reserve_run(state: PinnedState, fingerprint: str) -> _run_ledger_models.AgentRunLedger:
    """Charge one run to this issue and record the launch it was charged for, in memory only."""
    state.set(_run_ledger_values.AGENT_RUNS_USED, _run_ledger_values._runs_used(state) + 1)
    state.set(_run_ledger_values.AGENT_RUN_RESERVATION, _run_ledger_models.RunPhase.RESERVED)
    state.set(_run_ledger_values.AGENT_RUN_FINGERPRINT, fingerprint)
    return _read_ledger(state)


def _start_reserved_run(state: PinnedState, owed_at: int | None = None) -> bool:
    """Move a standing reservation to `started`.

    Returns whether there was one to move. An issue holding no reservation is
    not given one here: the charge is what a reservation stands for, and one
    minted at the spawn would be a launch nothing paid for. A launch owed
    exactly once records the count it was owed at, `owed_at`, in this same
    staging (`run_ledger_values.AGENT_RUN_OWED_STARTED`), and settles the
    replacement it was still owed.
    """
    if _run_ledger_values._reservation(state) is None:
        return False
    state.set(_run_ledger_values.AGENT_RUN_RESERVATION, _run_ledger_models.RunPhase.STARTED)
    if owed_at is not None:
        state.set(_run_ledger_values.AGENT_RUN_OWED_STARTED, owed_at)
        state.state_data.pop(_run_ledger_values.AGENT_RUN_OWED_REPLACEMENT, None)
    return True
