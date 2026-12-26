# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The push a human's adjudication already accepted, made from the settlement.

No measurement, because there is nothing left to measure: a verdict read this
exact diff and said it ships as one change. Where this seam sits among the
pushes onto an open pull request is in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.git import push_questions as _push_questions
from orchestrator.git.measurement import commits as _measurement_commits
from orchestrator.git.verification import status as _worktree_status
from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.workflow.stages.implementing import (
    late_approval_reading as _late_approval_reading,
    late_gate_models as _late_gate_models,
    late_publication as _publication_gate,
    late_publication_state as _late_publication_state,
    late_push as _push,
)

log = logging.getLogger("orchestrator.workflow")


# The revision a checkout's own head is named by.
_HEAD = "HEAD"


def _publishes_approved(gate: _late_gate_models._Gate, branch: str) -> bool:
    """Push a commit an authorized settlement accepted onto the publication it names.

    No measurement, because there is nothing left to measure: a human read
    this exact diff and said it ships as one change, and the record that said
    so is what the approval beside it came from. What the push still owes is
    the two things every gated one owes -- it publishes the commit that was
    decided rather than whatever the checkout became, and it is pinned to the
    head the reading was taken over, so a pull request somebody moved while
    the adjudication was open rejects it instead of being overwritten.

    What it does NOT skip is the checkout: the same two proofs every publication
    takes are taken here -- the tree is provably clean, and `HEAD` is still the
    commit that was accepted -- because what a verdict licenses is one commit
    and only it.

    Work that ENDED is refused immediately before the push, on the same terms
    and through the same owner every gated publication refuses one. This road
    reaches the transport directly rather than through the gated call, so the
    barrier that call makes has to be made here too.

    The checkout is proven the issue's own last of all, after those reads
    (`creation._proven_checkout`); a refusal raises `naming.BranchRefused` with
    nothing pushed or parked, and the approval left on the record for a retry
    over the issue's own checkout.

    The lease is required rather than defaulted: nothing measures this
    candidate again.

    False is a refusal or a push that did not land, and the caller parks for
    all of them: the approval and its lease are still on the record, so the
    retry asks for the same commit against the same head once the checkout is
    back where the verdict left it -- or, where what ended was the publication
    itself, once a human has said what an accepted commit with no pull request
    to join should do.

    The settlement rides the same call the gated tail makes, so a permission
    a rewrite left standing is answered here too -- and it is answered with no
    permit behind it, deliberately: nothing on this road asks `late_transfer`
    anything, so what it may do is drop a permission this publication has gone
    PAST and never carry a verdict over.
    """
    approved = _late_approval_reading._approved_commit(gate.state)
    lease = _late_approval_reading._approved_lease(gate.state)
    if not approved or not lease or not _standing_on(gate.worktree, approved):
        return False
    published = _publication_gate._PublishedCandidate(
        held=False, revision=approved, lease=lease,
        # The publication this road's own reconciliation proved on the way in
        # -- the number it recorded once it had held that pull request to its
        # state, its repository, its branch and the frozen head. Carried so
        # the receipt the push behind this writes names the publication it went
        # onto: this road freezes no entry, so there is nothing else for the
        # write to read one off, and a receipt without it leaves the next
        # recovery with a branch to search rather than a number to prove.
        pull_request=_late_publication_state._recorded_pull_request(gate.state),
    )
    if _publication_gate._publication_ended(gate):
        return False
    _worktree_creation._proven_checkout(gate.spec, gate.issue.number, gate.worktree)
    with _push_questions.asked_before_the_push(
        _worktree_creation._proven_checkout, gate.spec, gate.issue.number, gate.worktree,
    ):
        landed = _push._pushed(gate, branch, published)
    if not landed:
        return False
    # No post-push proof is owed HERE: the settlement takes `_standing_on`
    # again on the far side of this push, and the retry that finds the
    # push already landed takes the same reading with no push of its own.
    _push._publication_paid(gate, published, False)
    return True


def _standing_on(worktree: Path, approved: str) -> bool:
    """Whether this checkout is still the accepted commit, cleanly.

    Both halves, and both PROVED: a `git status` that established nothing
    names no paths, which is what a clean tree names too, and a revision this
    host cannot peel is not a head that matches anything. Either failure is a
    checkout the verdict was not taken over.
    """
    if not _worktree_status._worktree_status(worktree).is_clean:
        log.error(
            "the checkout at %s is not provably clean; refusing to publish "
            "the accepted commit %s from it", worktree, approved,
        )
        return False
    proved = _measurement_commits._prove_candidate_commit(worktree, _HEAD)
    if proved.is_frozen and proved.sha == approved:
        return True
    log.error(
        "the checkout at %s stands on %s rather than the accepted commit %s; "
        "refusing to hand an unmeasured checkout to the stage behind this",
        worktree, proved.sha or "an unreadable head", approved,
    )
    return False
