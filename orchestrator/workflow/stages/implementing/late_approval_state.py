# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Write publication approval coordinates together and retain their existing basis.

An approval already naming the candidate keeps its basis exactly as the
record holds it, readable or not. Clearing the approval also clears route
spends, since those steps are owed only by that publication.
"""
from __future__ import annotations

from orchestrator.github import (
    pinned_state as _pinned_state,
)
from orchestrator.workflow.late_split import (
    exemption_reading as _exemption_reading,
    state as _late_state,
)
from orchestrator.workflow.stages.implementing import (
    late_approval_reading as _late_approval_reading,
    late_gate_models as _late_gate_models,
    state as _state,
)


def _approve(
    state: _pinned_state.PinnedState,
    candidate_sha: str,
    lease: str,
    basis: _late_approval_reading.LateApprovalBasis | str | None,
) -> None:
    """Record the commit a publication is owed, what pins it, and its grounds.

    The three are written together because they are spent together and mean
    nothing apart: a lease with no approval names a head nobody owes a push
    for, an approval whose lease was dropped is the one that force-pushes over
    whatever the pull request has become, and one whose basis was dropped is a
    debt a later tick has to GUESS the provenance of -- which is the guess
    that publishes an adjudication's debt as though this gate had counted it.

    The basis is handed in rather than derived, because the owner granting an
    approval is the only one that knows: the records standing around it are
    the same on every road, and a reader can tell them apart only if the
    writer said so.

    `None` and a bare string are a caller carrying forward the basis a
    standing approval holds where that basis does not read -- the field
    absent or `null`, or a value outside the vocabulary -- and each is written
    back as it was: the record's own claim to grounds it cannot show, which
    the readers fail closed on (`_unreadable_approval`). A caller inventing a
    basis here would answer a question it was never in a position to, and
    turn that claim into a decision nobody made.
    """
    state.set(_state._APPROVED_SHA, candidate_sha)
    state.set(_state._APPROVED_LEASE, lease or None)
    state.set(_state._APPROVED_BASIS, None if basis is None else str(basis))


def _owes_a_publication(
    state: _pinned_state.PinnedState, candidate_sha: str,
) -> None:
    """Record that this commit is owed a push, on whatever grounds it has.

    The write for a caller holding one commit and no lease, which is the
    implementing seam: nothing froze a publication head there because there is
    no pull request yet, and the push that opens one reads the remote for
    itself. The gate's own debt writer declines for exactly that reason, so
    this seam mints its own -- and it has two callers, since the publication
    that normally does it is skipped whenever the checkout stopped being the
    commit that was approved.

    The grounds are CARRIED where an approval already stands for this very
    commit, since nothing about a checkout that moved changes what the
    publication was allowed on -- and an approval whose basis does not read is
    carried as it stands, not upgraded: turned into `unmeasured` here, a claim
    the readers refuse would become debt this workflow owns, which is a bypass
    nobody would ever revalidate.

    Where no approval stands for the commit, the grounds are the record's.
    The exemption CLAIM decides -- presence, not readability, since a field a
    hand edit truncated still says an adjudication happened and only fails to
    say which commit -- so a comment carrying one leaves the adjudication's
    debt, to be revalidated like every other debt a human's gesture is behind.
    A comment carrying none leaves `unmeasured`, which is what every road
    reaching here on such an issue is: a receipt the remote already carries, a
    permit, a candidate the switch kept out of the gate -- records this
    workflow made for itself and re-derives on the next tick, so each answers
    for its own bypass.

    The whole group goes down either way rather than the commit alone. A
    commit with a lease left over from some other attempt beside it is the
    pair disagreeing with itself, which the reconciliation ahead of the next
    handler reads as damage.
    """
    if _late_approval_reading._approved_commit(state) == candidate_sha:
        _approve(state, candidate_sha, "", _standing_basis(state))
        return
    _approve(state, candidate_sha, "", _minted_basis(state))


def _minted_basis(state: _pinned_state.PinnedState) -> _late_approval_reading.LateApprovalBasis:
    """What a debt this seam mints for a commit no approval names rests on.

    Read off the exemption CLAIM rather than off the commit it names, and
    conservatively: an issue that never entered an adjudication carries no
    such field, while one whose field is unreadable carries the claim that one
    happened and no way to say what it was about. Read alike, the second is
    how an adjudication's publication debt comes to be recorded as this
    workflow's own -- the one write a later reader spends without asking
    anybody.

    What the conservative answer costs is a measurement on an issue whose
    adjudication is long over and whose candidate this gate really did admit
    for itself. What the other answer costs is the bypass.
    """
    if state.carries(_exemption_reading.LATE_EXEMPT_SHA):
        return _late_approval_reading.LateApprovalBasis.ADJUDICATION
    return _late_approval_reading.LateApprovalBasis.UNMEASURED


def _standing_basis(
    state: _pinned_state.PinnedState,
) -> _late_approval_reading.LateApprovalBasis | str | None:
    """What the standing approval rests on, exactly as the record holds it.

    The debt a caller re-records is the one that was already there -- the same
    commit, now the head the pull request stands on -- so what it rests on is
    whatever granted it. Carried forward rather than re-decided, since nothing
    about a checkout that stopped being what went out changes the grounds a
    publication was allowed on.

    A basis that does not read -- absent, `null`, or a value this build
    cannot name -- is handed back VERBATIM: it is no decision, it is a record
    claiming grounds it cannot show, and the readers fail closed on exactly
    that shape. Answered `unmeasured` instead, one carry-forward would promote
    it to a decision nobody made, and the next tick would spend the debt
    without asking anyone.

    Where no approval stands at all -- the whole group null, the record of no
    transaction -- there are no grounds to carry, and the answer is what a
    debt minted now rests on (`_minted_basis`): a claim put back over a landed
    commit no debt was standing for is the push a record this workflow made
    licensed, or the adjudication's, never one without a basis.
    """
    if all(state.get(key) is None for key in _late_approval_reading._APPROVAL_KEYS):
        return _minted_basis(state)
    standing = _late_approval_reading._approved_basis(state)
    if standing:
        return _late_approval_reading.LateApprovalBasis(standing)
    return state.get(_state._APPROVED_BASIS)


def spend_approval(gate: _late_gate_models._Gate) -> str:
    """Apply the route's bookkeeping and return the superseded head for the push receipt."""
    superseded = gate.entry.published_sha if gate.entry else _late_approval_reading._approved_lease(gate.state)
    _late_gate_models._spend(gate.state, gate.spends)
    _forget_approval(gate.state)
    return superseded


def _forget_approval(state: _pinned_state.PinnedState) -> None:
    """Drop a debt that is paid, superseded, or being adjudicated instead.

    What the route still owed goes with it. Those obligations outlive the
    generation that froze them only so the tick that finally lands this commit
    can close them; past that push there is nothing left to close, and a group
    left standing would be restored by the next approval on this issue and
    applied to a round it was never owed for.
    """
    for key in _late_approval_reading._APPROVAL_KEYS:
        state.set(key, None)
    _late_state.write_late_spends(state, ())
