# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The push a gated publication makes, and everything it spends.

The effect half: measuring, pushing, and settling what the push paid are one
decision, so the gated pushes onto a pull request the remote already carries
make all three through the one call here, and the receipt, the debt, the
route's bookkeeping, and a rewrite's exemption go out in one write past it.
Which pushes go through it, and the checkout proofs and the ending barrier
around the push, are in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, replace as _replace

from orchestrator.git import branch_transport as _branch_transport, push_questions as _push_questions
from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import report_delivery as _report_delivery
from orchestrator.workflow.stages.implementing import (
    checkout_guards as _checkout,
    late_approval_reading as _late_approval_reading,
    late_approval_state as _late_approval_state,
    late_gate_models as _late_gate_models,
    late_publication as _publication_gate,
    late_publication_state as _late_publication_state,
    late_rotation as _rotation,
    late_transfer_telemetry as _transfer_telemetry,
)
from orchestrator.workflow.stages.implementing.late_transport import Transport
from orchestrator.workflow.stages.implementing.state import _APPROVED_SHA

log = logging.getLogger("orchestrator.workflow")


@dataclass(frozen=True)
class _PushedCandidate:
    """What one gated publication did with the candidate it was handed.

    Three answers rather than two, because each owes its caller something
    different. `held` is a candidate this call did not hand on. Either the
    gate held the candidate before any push --
    among others parked, handed to the adjudication, or refused over work no
    report describes, which parks nothing and leaves the debt and any park
    the caller's state already carries -- or a push landed and the checkout
    proof behind it refused the handoff. `landed` is the push that went out
    behind a proof that held. Past either landing the settlement
    (`_publication_paid`) writes only what the comment does not already say,
    and its answer is not checked, so neither says the receipt or the spent
    debt reached the comment.
    Neither is the push that was allowed and then failed, which is the
    caller's own to park for: only it knows what a failed push means where it
    stands.

    `refused` narrows the first and carries the gate's own flag
    (`_GateVerdict.refused`).
    """

    held: bool = False
    landed: bool = False
    refused: bool = False


def _publishes(
    gate: _late_gate_models._Gate,
    branch: str,
    entered: _late_gate_models._Entered = _late_gate_models._UNENTERED,
    *,
    transport: Transport | None = None,
) -> _PushedCandidate:
    """Measure this candidate, push what it earned, and spend what it paid.

    `entered` is what the caller already established and this owner may not
    re-read: a stage a same-tick relabel wrote, and the head the caller pinned
    its own decision to. The BRANCH is added to it here, because this is where
    the two facts meet -- the entry the gate freezes has to be about the pull
    request this push will actually land on, and nothing else in the call has
    both the branch and the reading in hand. The branch is checked against
    the pull request, not recorded; where an entry is frozen, the record keeps
    its stage, pull request, and head (`late_records`), and the call the
    switch keeps out of the gate freezes none.

    `transport` replaces the push and nothing else. It is handed the answer
    the gate gave, reads what its push is decided on, and makes the push that
    answer licenses or refuses it; the ending barrier is asked between its
    reading and its push, and the proof and the settlement after the push,
    exactly as they are around the branch push every other caller makes.

    The caller's terms are applied to the subject once, here, so every step
    below is about the same one. The answer half replaces them again on its
    own copy for the entry it freezes; what that copy cannot carry back is
    what the steps PAST it need -- the fields a landed push closes, which ride
    the receipt's own write.
    """
    if gate.state.get(_report_delivery.UNREPORTED_WORK):
        log.info(
            "issue=#%d holds a publication over work no report describes; "
            "pushing nothing until one is recorded", gate.issue.number,
        )
        return _PushedCandidate(held=True)
    _worktree_creation._proven_checkout(gate.spec, gate.issue.number, gate.worktree, rebasing=True)
    gate = _replace(
        gate,
        candidate=entered.candidate,
        spends=entered.spends,
        rewrite=entered.rewrite,
        permit_only=entered.permit_only,
    )
    published = _publication_gate._holds_published_work(
        gate, _replace(entered, branch=branch),
    )
    if published.held:
        return _PushedCandidate(held=True, refused=published.refused)
    published = _repinned(published)
    # A transport's own reading spends requests too, so the barrier waits for
    # it: asked ahead of it, an ending landing during that reading would be
    # answered one push too late. It is asked whatever that reading answered,
    # since a publication that ended is held for its cleanup rather than
    # parked as a push that failed.
    ready = transport is None or transport.reads(gate, branch, published)
    if _publication_gate._publication_ended(gate):
        return _PushedCandidate(held=True)
    _worktree_creation._proven_checkout(gate.spec, gate.issue.number, gate.worktree, rebasing=True)
    push = _pushed if transport is None else transport.pushes
    # The transport prepares the push in the worktree after that proof, so the
    # same proof is the push's own question, asked immediately before `git push`.
    with _push_questions.asked_before_the_push(
        _worktree_creation._proven_checkout, gate.spec, gate.issue.number, gate.worktree, rebasing=True,
    ):
        landed = ready and push(gate, branch, published)
    if not landed:
        return _PushedCandidate()
    # The proof comes first and its answer rides the settlement's own write,
    # so a failed proof's debt goes down with the receipt rather than one
    # write behind it. A push whose handoff that proof refuses is held rather
    # than landed.
    landed = not _publication_paid(gate, published, _unproven_checkout(gate, published.revision))
    return _PushedCandidate(held=not landed, landed=landed)


def _repinned(
    published: _publication_gate._PublishedCandidate,
) -> _publication_gate._PublishedCandidate:
    """Lease a publication the remote already carries against itself.

    What it changes is the LEASE and nothing else, and only where the head
    this tick froze IS the candidate. Named exactly, so work committed on
    top of the published commit is the
    fresh candidate it is and gets the reading it is owed -- and every other
    candidate is handed back exactly as the gate answered it, lease included.
    """
    if not published.revision or published.standing != published.revision:
        return published
    return _replace(published, lease=published.standing)


def _unproven_checkout(gate: _late_gate_models._Gate, published: str) -> bool:
    """Refuse the handoff where the checkout stopped being what was pushed.

    It makes no pinned write of its own, and that is what makes it crash-safe:
    the refusal's state rides the settlement's own pinned write behind it, so
    a refusal and the receipt it refuses over land on the record together or
    not at all. A checkout guard that refuses may already have posted its park
    notice, which is visible on the thread before that write.

    The two readings of the commit are asked only where the push had a commit
    to be about; whose checkout it is is asked either way, and again behind
    them.
    """
    if not _checkout._still_its_own(gate.spec, gate.issue.number, gate.worktree):
        return True
    if not published:
        return False
    moved = _checkout._moved_after_the_push(
        gate.gh, gate.issue, gate.state, published, gate.worktree,
    )
    if moved or _checkout._dirtied_after_the_push(
        gate.gh, gate.issue, gate.state, published, gate.worktree,
    ):
        return True
    return not _checkout._still_its_own(gate.spec, gate.issue.number, gate.worktree)


def _pushed(
    gate: _late_gate_models._Gate,
    branch: str,
    published: _publication_gate._PublishedCandidate,
) -> bool:
    """Push the commit the gate let through, where it named one, onto the head it froze.

    A candidate the switch kept out of the gate and its checkout could not
    name (`late_publication._unentered`) is pushed with no revision, as the
    branch stands.

    The one place the two frozen commits are spent, so no seam past the gate
    has to remember to spend them.

    Where the answer carries no lease -- the switch kept the candidate out of
    the gate and its caller established none -- the push reads the remote for
    itself, HERE rather than inside the transport, and the checkout proven the
    issue's own behind that reading: left to the transport, the read would
    run after every proof this owner takes, and a tree switched onto the flat
    branch while it ran would be published from. A remote that would not say
    is a failed push.
    """
    lease = published.lease
    if not lease:
        lease = _branch_transport._remote_branch_read(gate.spec, gate.worktree, branch).sha
        if lease is None:
            return False
        _worktree_creation._proven_checkout(gate.spec, gate.issue.number, gate.worktree, rebasing=True)
    return _branch_transport._push_branch(
        gate.spec, gate.worktree, branch,
        revision=published.revision or None,
        force_with_lease=lease,
    )


def _publication_paid(
    gate: _late_gate_models._Gate,
    published: _publication_gate._PublishedCandidate,
    unproven: bool,
) -> bool:
    """Settle what a push that landed paid, and what it still owes; whether the handoff is held.

    The receipt, the paid debt, the route's bookkeeping, a rewrite's rotation,
    and the claim an `unproven` checkout owes -- the whole approval, both
    halves the landed commit -- go down in one write whose answer is not
    checked. Nothing is written where
    the comment already says all of it, or where nothing could name the commit.

    That rotation is asked whether or not anything else here is owed, because
    it is a different question with a different answer: a comment whose
    receipt already names this commit still owes the move if the write that
    should have carried it was lost, and a settlement that skipped it there
    would never come back for it.

    Where `unproven` is false, a checkout no longer the issue's own behind the
    write holds the handoff, its claim put down in a write of its own.
    """
    if not published.revision:
        return unproven
    landed = published.revision
    rotation = _rotation._rotates_the_exemption(gate, published)
    settling = _owes_a_settlement(gate.state, landed)
    if not (settling or unproven or rotation.staged):
        return False
    # Read before the drop below takes them: the accepted road keeps the head
    # this push replaced on the approval's own lease, and the claim an
    # unproven landing puts back rests on whatever granted the debt this one
    # is paying. Read after the drop, that claim would say `unmeasured` for a
    # debt an operator's gesture was behind, which is provenance no reader
    # past this write could recover.
    standing = _late_approval_state._standing_basis(gate.state)
    if settling:
        superseded = (
            gate.entry.published_sha if gate.entry
            else _late_approval_reading._approved_lease(gate.state)
        )
        _late_gate_models._spend(gate.state, gate.spends)
        _late_approval_state._forget_approval(gate.state)
        _late_publication_state._record_publication(
            gate.state, landed, superseded, published.pull_request,
        )
    if unproven:
        _late_approval_state._approve(gate.state, landed, landed, standing)
    gate.gh.write_pinned_state(gate.issue, gate.state)
    _transfer_telemetry._reports_the_transfer(gate, rotation)
    if unproven or _checkout._still_its_own(gate.spec, gate.issue.number, gate.worktree):
        return unproven
    _late_approval_state._approve(gate.state, landed, landed, standing)
    gate.gh.write_pinned_state(gate.issue, gate.state)
    return True


def _owes_a_settlement(state: PinnedState, published: str) -> bool:
    """Whether the pinned comment still disagrees with the push that landed.

    Two ways it can. The receipt may name a different commit. And a debt may
    still say this one is owed a push.

    The approval halves are read RAW rather than through the fail-closed
    readers beside them: a hand-edited value is not an approval, but it is
    still something on the comment that the write below clears.
    """
    if _late_publication_state._published_commit(state) != published:
        return True
    return any(
        state.get(key) is not None
        for key in (_APPROVED_SHA, _pinned_keys.LATE_APPROVED_LEASE)
    )
