# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read transfer debt and publication receipts before accepting a recovered rebase.

An unreadable approval or missing whole receipt cannot prove settlement. What
accounts for a landing is in `docs/state-machine.md#pinned-state` ("Late
generation state").
"""
from __future__ import annotations

from orchestrator.git.base_sync import (
    transfer_values as _transfer_values,
)
from orchestrator.git.base_sync.models import (
    _AutoRebaseRecoveryContext,
)
from orchestrator.github.pinned_state import PinnedState

# The two handoffs a landed rewrite can be ACCOUNTED for under: the transfer
# finished, or none was ever granted and the ordinary gate published it. Both
# leave a receipt naming the commit, which is what the accounting is read off.
_ACCOUNTABLE = frozenset((_transfer_values._Handoff.SETTLED, _transfer_values._Handoff.UNRECORDED))


# Why a rewrite the pull request already carries is one the pinned comment
# cannot account for. Each is worded for the operator who has to reconcile it,
# because what they all end in is a park nobody but a human clears.
_UNREADABLE_CLAIM = (
    "a transfer record this build cannot read whole is standing over the "
    "commit this issue exempts"
)

_UNSETTLED_CLAIM = "the transfer standing here is `{handoff}` rather than over"

_UNRECEIPTED = (
    "no whole receipt on the pinned comment records `{published}` as pushed "
    "from `{anchor}` onto PR #{publication}, so whether the verdict this "
    "rebase was carrying ever moved cannot be said"
)

_UNPAID = (
    "a push is still recorded as owed for `{owed}`, so the write that should "
    "have settled this publication did not land whole"
)

_DAMAGED_DEBT = (
    "an approval standing over this publication cannot be read whole, so "
    "whether a push is still owed for it cannot be said"
)


def _outstanding_or_unvouched(state: PinnedState, rewrite) -> _transfer_values._Handoff:
    """A permission for the head in hand, held to the debt written with it.

    A permission standing beside a debt that names another commit, another
    lease, or nothing at all is a comment something took apart. Read as
    outstanding, the settlement re-asks the permit -- and a permit that grants
    RE-WRITES both records, so the missing half would be reconstructed from
    the very claim nobody could check and the push would go out under it.

    A debt with no basis this build can name is refused alike, since the commit
    and the lease beside it may still agree.
    """
    from orchestrator.workflow.stages.implementing import late_approval_reading as _late_approval_reading
    if _late_approval_reading._unreadable_approval(state):
        return _transfer_values._Handoff.UNVOUCHED
    owed = _late_approval_reading._approved_commit(state) == rewrite.to_sha
    if owed and _late_approval_reading._approved_lease(state) == rewrite.lease:
        return _transfer_values._Handoff.OUTSTANDING
    return _transfer_values._Handoff.UNVOUCHED


def _unaccounted_publication(
    context: _AutoRebaseRecoveryContext, local_head: str, carried: _transfer_values._Handoff,
) -> str:
    """Why a rewrite the pull request already carries is unexplained, or "".

    An issue carrying no verdict has no transfer for a missing record to strand.

    On an issue that WAS carrying one it is the opposite. The anchor is the
    only thing that brings this recovery back, so clearing it over an
    exemption still on the old commit, a debt nothing paid, or a receipt
    nobody wrote could leave a later tick to measure the rewrite as a fresh
    candidate -- past the same ceiling, and back into adjudication with the
    pull request already carrying the work.

    The receipt is read WHOLE, since one that names the commit alone may be from
    rounds ago, vouching for any pull request somebody rewound onto it.
    """
    if carried == _transfer_values._Handoff.NOTHING:
        return ""
    if carried not in _ACCOUNTABLE:
        if carried == _transfer_values._Handoff.UNVOUCHED:
            return _UNREADABLE_CLAIM
        return _UNSETTLED_CLAIM.format(handoff=carried)
    if not _receipted(context, local_head, carried):
        return _UNRECEIPTED.format(
            published=local_head,
            anchor=context.pending_pre_rebase_sha,
            publication=context.pr_number,
        )
    return _unsettled_debt(context.state)


def _unsettled_debt(state: PinnedState) -> str:
    """Why the debt beside a receipted publication is unfinished, or "".

    Unfinished is an approval still standing, or one this build cannot read back
    whole. The second is asked first, since the fail-closed readers answer "nothing
    owed" for a commit a hand edit truncated. Why either says the settling write did
    not land whole is in `docs/state-machine.md#pinned-state` ("Late generation
    state").
    """
    from orchestrator.workflow.stages.implementing import late_approval_reading as _late_approval_reading
    if _late_approval_reading._unreadable_approval(state):
        return _DAMAGED_DEBT
    owed = _late_approval_reading._approved_commit(state)
    return _UNPAID.format(owed=owed) if owed else ""


def _receipted(
    context: _AutoRebaseRecoveryContext, local_head: str, carried: _transfer_values._Handoff,
) -> bool:
    """Whether a whole receipt dates this landed rewrite to the attempt.

    The receipt this attempt's own push leaves is pinned to the anchor, and
    either accountable handoff may show that one. A SETTLED transfer can show one more:
    the leased no-op's. A push that found the pull request already standing on
    the rewrite freezes and receipts the head it stood on, so its receipt is
    leased against the commit itself -- which on its own dates nothing, since
    a rewind leaves the same shape. What dates it is the permission it
    settled, called SETTLED only once its lease is this anchor, its commit
    this head, and its publication this attempt's, so a self-leased receipt
    onto the same pull request is that settlement's account and no other.
    """
    if _receipted_publication(context) == local_head:
        return True
    if carried != _transfer_values._Handoff.SETTLED:
        return False
    from orchestrator.workflow.stages.implementing import late_publication_state as _late_publication_state
    return _late_publication_state._publication_from(
        context.state, local_head, context.pr_number,
    ) == local_head


def _rolled_back_publication(
    context: _AutoRebaseRecoveryContext, local_head: str, carried: _transfer_values._Handoff,
) -> bool:
    """Whether the record says this replay reached a remote no longer on it.

    Asked once the pull request has been proved to be standing somewhere other
    than the commit the checkout carries. Two records are asked whether the
    replay was there: a transfer that SETTLED, whose write says the exemption
    moved onto a commit the pull request really had, and the whole receipt
    beside it, which says the same thing for a replay no permit ever licensed.
    False says only that neither says so, since a push can land and lose its
    receipt. What a retry could do to a rollback is
    `workflow/auto_rebase/replay_checkout_parks._park_announced_recovery`'s to say.
    """
    if carried == _transfer_values._Handoff.SETTLED:
        return True
    return bool(local_head) and _receipted_publication(context) == local_head


def _receipted_publication(context: _AutoRebaseRecoveryContext) -> str:
    """The commit this attempt's own push is recorded as having landed, or "".

    Dated by both terms the recovery supplies: the anchor its attempt pinned,
    and the pull request it is finishing, which a replacement opened over the
    same ref is not.
    """
    from orchestrator.workflow.stages.implementing import late_publication_state as _late_publication_state
    return _late_publication_state._publication_from(
        context.state, context.pending_pre_rebase_sha, context.pr_number,
    )


def _foreign_debt(
    context: _AutoRebaseRecoveryContext, local_head: str,
) -> bool:
    """Whether a debt no standing permission explains is somebody else's.

    A debt on its own has one honest shape: the approval
    the ordinary gate records for THIS replay before its push -- the commit on
    this checkout, leased to this attempt's anchor, and readable whole.

    Anything else is a claim: the refresh's freeze lets a debt through on its lease
    alone. Read as no transfer, the replay could be measured and force-pushed and
    the gate's own write replace that debt with one of its
    own -- overwriting the only account of the push it recorded.
    """
    from orchestrator.workflow.stages.implementing import late_approval_reading as _late_approval_reading
    if _late_approval_reading._unreadable_approval(context.state):
        return True
    owed = _late_approval_reading._approved_commit(context.state)
    if not owed:
        return False
    if owed != local_head:
        return True
    return _late_approval_reading._approved_lease(context.state) != (
        context.pending_pre_rebase_sha
    )
