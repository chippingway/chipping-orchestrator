# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The reviewer round a fix owes, as the pinned pair frozen before its push.

`review_round` is what `MAX_REVIEW_ROUNDS` counts. The value a fix owes it is read ONCE,
before the push, and carried from there. Why, and which write closes the pair, for a push the
size gate holds as for one that landed, is in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    report_delivery as _report_delivery,
    report_delivery_state as _delivery_state,
    report_record_state as _record_state,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
)


def _next_review_round(state: PinnedState) -> int:
    """The value `review_round` takes next."""
    return int(state.get(_pinned_keys.REVIEW_ROUND) or 0) + 1


def _spends_next_round(state: PinnedState) -> _late_gate_models._Spends:
    """The round this route lands on, as the pair it freezes."""
    return _late_gate_models._Spends(fields=(
        (_pinned_keys.REVIEW_ROUND, _next_review_round(state)),
    ))


def _spends_a_requested_round(round_n: int) -> _late_gate_models._Spends:
    """The round and the replay anchor one reviewer-requested fix closes.

    The round is the REVIEWER's rather than the counter's: the round that reviewer
    ran as, one further on. The anchor is the reviewer-feedback comment a
    `/orchestrator continue` on a
    session-failure park would have replayed, which the handover consumes.
    """
    return _late_gate_models._Spends(fields=(
        (_pinned_keys.REVIEW_ROUND, round_n + 1),
        (_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID, None),
    ))


def _spends_for_an_owed_publication(state: PinnedState) -> _late_gate_models._Spends:
    """The round a publication a park still owes lands on.

    Nothing, where an `in_review` requirements edit already reset the budget
    for exactly this publication (`OWED_ROUND_RESET`).

    Nothing either where an owed report's own RECORD carries the round: the
    write completing the publication is what spends it, so a publication
    counting a round here would count the same one twice.

    The RECORD is asked rather than the debt, because the two part company:
    the drift resume (`drift`) records a report carrying no bookkeeping
    at all, since its own disposition bumps the round -- and where that push
    failed, the publication a park still owes is what counts it. The pending
    record is asked only where no delivered one reads: the frozen pairs
    travel with the debt.

    The ordinary next round otherwise.
    """
    if state.get(_report_delivery.OWED_ROUND_RESET):
        return _late_gate_models._SPENDS_NOTHING
    recorded = (
        _delivery_state.read_delivered_report(state)
        or _record_state.read_pending_report(state)
    )
    if recorded is not None and recorded.spends:
        return _late_gate_models._SPENDS_NOTHING
    return _spends_next_round(state)


def _bump_review_round(
    state: PinnedState, owed: _late_gate_models._Spends,
) -> None:
    """Count the round a fix that reached the pull request has spent, from the pair the caller froze."""
    _late_gate_models._spend(state, owed)
