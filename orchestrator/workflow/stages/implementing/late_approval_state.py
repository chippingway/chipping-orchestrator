# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Write publication approval coordinates together, issuing or carrying their basis.

A new approval is issued on a basis this build names. One already naming the
candidate carries its basis forward: a readable one as it is, an unreadable
one still unreadable. Clearing the approval also clears route
spends, since those steps are owed only by that publication. What each
basis means is in `docs/state-machine.md#pinned-state` ("Late generation
state").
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

    `None` and a bare string are a caller carrying forward the basis a
    standing approval holds where that basis does not read -- the field
    absent or `null`, or a value outside the vocabulary. Each is written back
    still unreadable, a bare string as it was and `None` as `null` (an absent
    field becomes present), so the readers keep failing closed on it
    (`_unreadable_approval`).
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
    itself.

    The grounds are CARRIED where an approval already stands for this very
    commit, since nothing about a checkout that moved changes what the
    publication was allowed on -- and an approval whose basis does not read is
    carried still unreadable, not upgraded (`_standing_basis`). Where none stands,
    the grounds are the record's (`_minted_basis`).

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
    """What the standing approval rests on, carried forward.

    A basis that does not read stays unreadable: a value this build cannot
    name comes back verbatim, and an absent or `null` field as None. Where no
    approval stands at all
    -- the whole group null, the record of no transaction -- the answer is
    what a debt minted now rests on (`_minted_basis`), never no basis.
    """
    if all(state.get(key) is None for key in _late_approval_reading._APPROVAL_KEYS):
        return _minted_basis(state)
    standing = _late_approval_reading._approved_basis(state)
    if standing:
        return _late_approval_reading.LateApprovalBasis(standing)
    return state.get(_state._APPROVED_BASIS)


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
