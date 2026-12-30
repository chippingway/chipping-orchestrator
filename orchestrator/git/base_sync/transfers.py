# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Determine the exemption handoff left by a clean rebase or interrupted transfer.

A permission must name this attempt before its phase can classify the
handoff. Damaged or stranded claims remain unvouched, and a published
rotation must still agree with the issue's current exemption. What each handoff
stands for is in `docs/state-machine.md#pinned-state` ("Late generation
state").
"""
from __future__ import annotations

from orchestrator.git.base_sync import (
    transfer_attempts as _transfer_attempts,
    transfer_publication as _transfer_publication,
    transfer_values as _transfer_values,
)
from orchestrator.git.base_sync.models import (
    _AutoRebaseRecoveryContext,
)
from orchestrator.github.pinned_state import PinnedState


def _carried_by(
    context: _AutoRebaseRecoveryContext, local_head: str,
) -> _transfer_values._Handoff:
    """How far the transfer this interrupted rebase was making got.

    Asked of the EXEMPTION first, before any permission standing beside it is
    believed. A permission is a claim about moving one verdict, and what says
    which verdict is the exemption and the identity under it.

    Asked by PRESENCE where the record has to be absent for the answer to be
    `NOTHING`, which is the difference between an issue that never earned a
    verdict and one whose record something damaged. The fail-closed readers
    answer both with a bare None -- rightly, since the gate's only move is to
    measure -- and a caller that took that for "no verdict in flight" would
    finish a route over an exemption still naming the commit a human ruled on.

    Costs no git and no request.
    """
    from orchestrator.workflow.late_split import (
        exemption_reading as _exemption_reading,
        rewrite_reading as _rewrite_reading,
    )
    if _exemption_reading.unreadable_exemption(context.state) or (
        _rewrite_reading.stranded_transfer_proof(context.state)
    ):
        return _transfer_values._Handoff.UNVOUCHED
    standing = _standing_permission(context, local_head)
    if standing is not None:
        return standing
    if _transfer_publication._foreign_debt(context, local_head):
        return _transfer_values._Handoff.UNVOUCHED
    if _exemption_reading.read_exemption(context.state) is None:
        return _transfer_values._Handoff.NOTHING
    return _transfer_values._Handoff.UNRECORDED


def _standing_permission(
    context: _AutoRebaseRecoveryContext, local_head: str,
) -> _transfer_values._Handoff | None:
    """What a permission already on the comment says about this head, or None.

    None where the comment carries no claim this recovery has to answer for: no
    group at all, one the exemption has moved past, or a settled record that is the
    previous rotation's or names any other commit than the head in hand.

    Everything else is a claim, and one not this attempt's is refused rather than replaced: the
    group is the only account there is of how the exemption came to name what
    it names, and a caller that acted on one it could not tie to the attempt in
    front of it would be finishing somebody else's work.
    """
    from orchestrator.workflow.late_split import (
        rewrite_reading as _rewrite_reading,
    )
    if not _rewrite_reading.claims_the_exemption(context.state):
        return None
    authorization = _rewrite_reading.read_rewrite_authorization(context.state)
    if authorization is None:
        return _transfer_values._Handoff.UNVOUCHED
    settled = _transfer_values._is_settled(authorization)
    rewrite = authorization.rewrite
    if settled and rewrite.to_sha == context.pending_pre_rebase_sha:
        return None
    if rewrite.to_sha != local_head:
        return None if settled else _transfer_values._Handoff.UNVOUCHED
    return _claimed_by_this_attempt(context, authorization, local_head)


def _claimed_by_this_attempt(context, authorization, local_head) -> _transfer_values._Handoff:
    """What a whole permission for the head in hand is, once it is bound."""
    if not _transfer_attempts._made_by_this_attempt(context, authorization, local_head):
        return _transfer_values._Handoff.UNVOUCHED
    if _transfer_values._is_settled(authorization):
        return _transfer_values._Handoff.SETTLED
    return _transfer_publication._outstanding_or_unvouched(context.state, authorization.rewrite)


def _rotated_onto(state: PinnedState, local_head: str) -> bool:
    """Whether the record now says the verdict is on this commit.

    Read as the whole record rather than as the phase alone: a permission
    announcing itself published over fields nothing here understands has not been
    shown to have moved anything.
    """
    from orchestrator.workflow.late_split import (
        exemption_reading as _exemption_reading,
        rewrite_reading as _rewrite_reading,
        rewrite_values as _rewrite_values,
    )
    authorization = _rewrite_reading.read_rewrite_authorization(state)
    if authorization is None:
        return False
    if authorization.phase != _rewrite_values.LateRewritePhase.PUBLISHED:
        return False
    if authorization.rewrite.to_sha != local_head:
        return False
    return _exemption_reading.is_exempt(state, local_head)


def _left_mid_transfer(state: PinnedState) -> bool:
    """Whether a permission on this comment still says a push is owed.

    Asked of the record alone: no fetch, no checkout, no comparison.

    Any group beside an exemption the comment claims and cannot show answers yes,
    since nothing can then say which verdict the group is about. One the exemption
    has moved past answers no, as `_standing_permission` passes it over, for the
    reason `docs/state-machine.md#pinned-state` ("Pinned state") gives. Any other is
    `rewrite_reading.outstanding_permission`'s to answer, one this build cannot
    read back whole included.
    """
    from orchestrator.workflow.late_split import (
        exemption_reading as _exemption_reading,
        rewrite_reading as _rewrite_reading,
    )
    if not _rewrite_reading.carries_rewrite_authorization(state):
        return False
    if _exemption_reading.unreadable_exemption(state):
        return True
    if not _rewrite_reading.claims_the_exemption(state):
        return False
    return _rewrite_reading.outstanding_permission(state)
