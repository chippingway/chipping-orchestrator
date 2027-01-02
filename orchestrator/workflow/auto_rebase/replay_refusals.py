# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Refuse an unpublished recovery before evidence may authorize its retry.

Publication identity, an existing announcement, rollback, transfer integrity,
and checkout ownership are checked in that order. The road they stand on is in
`docs/state-machine.md#base-refresh` ("Base refresh").
"""
from __future__ import annotations

from orchestrator.git.base_sync import (
    attempts,
    replay_evidence as _replay_evidence,
    transfer_publication as _transfer_publication,
    transfer_values as _transfer_values,
)
from orchestrator.git.base_sync.models import (
    _AutoRebaseRecoveryContext,
    _AutoRebaseRecoverySnapshot,
)
from orchestrator.workflow.auto_rebase import (
    replay_checkout_parks as _replay_checkout_parks,
    replay_publication_parks as _replay_publication_parks,
    replay_transfer_parks as _replay_transfer_parks,
)


def _refused_before_the_retry(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
    carried: _transfer_values._Handoff,
) -> bool | None:
    """Take the park of the first refusal here that holds, or answer None where none does.

    The second, a finish's announcement, is asked by the mark's PRESENCE,
    whichever head it names, since this whole road is reached over a remote that
    is not standing on the checkout
    (`replay_checkout_parks._park_announced_recovery`).
    """
    if _replay_evidence._made_for_another_publication(context, completed):
        return _replay_publication_parks._park_foreign_publication_recovery(context, completed)
    if attempts._carries_an_announcement(context.state):
        return _replay_checkout_parks._park_announced_recovery(context, completed)
    return _refused_by_the_records(context, completed, carried)


def _refused_by_the_records(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
    carried: _transfer_values._Handoff,
) -> bool | None:
    """The three refusals about the commit itself, or None where none holds.

    A rolled-back publication takes precedence over a transfer nobody can vouch for
    and an unclaimed checkout.
    """
    if _transfer_publication._rolled_back_publication(context, completed.head, carried):
        return _replay_checkout_parks._park_rolled_back_recovery(context, completed)
    if carried == _transfer_values._Handoff.UNVOUCHED:
        return _replay_transfer_parks._park_unvouched_recovery(context, completed)
    if _replay_evidence._unclaimed_checkout(context, completed):
        return _replay_checkout_parks._park_unrecorded_recovery(context, completed)
    return None
