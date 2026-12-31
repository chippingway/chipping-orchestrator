# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The composed squash-and-publish entry point stage handlers call.

Sequencing the steps is the whole job: `planning` probes the branch before
anything here rewrites it, `squash_publication` answers a squash an earlier tick
did not finish, the publication the squash is about to force-push onto is entered where
the size gate is on, the terms of the rewrite go onto the pinned comment, and only
a plan that survived all of it and has a rewrite to make reaches
`rewrite._rewrite_squash`. Why each step comes before the next, and where a failure leaves
the branch, are in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

from dataclasses import replace

from orchestrator import config
from orchestrator.git.measurement import commits as measurement_commits
from orchestrator.git.publication import models, planning, standing
from orchestrator.git.verification import status as _worktree_status
from orchestrator.workflow.stages.implementing import late_collapse_state, late_rewrite
from orchestrator.workflow.stages.implementing.late_gate_models import _Gate
from orchestrator.workflow.stages.validating import squash_publication

_HEAD = "HEAD"

# Why the worktree is not the one this squash was planned over any more. Each
# is spelled as the park comment reads it, because what an operator has to
# reconcile differs by which of the two moved.
_DIRTIED_UNDER_THE_RECORD = "the tree stopped being provably clean"

_MOVED_UNDER_THE_RECORD = (
    "the plan was taken over `{planned}` and the checkout stands on `{head}`"
)

_RACED_THE_RECORD = (
    "the worktree stopped being the one this squash was planned over while its "
    "terms were being recorded ({refusal})"
)

_MOVED_UNDER_THE_READING = (
    "the worktree stopped being the one this squash was planned over while its "
    "pull request was being read ({refusal})"
)

# What a squash whose terms could not be recorded ahead of it is reported as.
_UNRECORDED_COLLAPSE = "{refusal}; the approved commits are still on the branch"


def _squash_and_force_push(
    gate: _Gate, branch: str, pr_number: int | None,
) -> models._SquashOutcome:
    """Squash the commits past the configured base ref into one, force-push with lease.

    `pr_number` is the pull request the squash subject references where
    `PR_REF_IN_SUBJECT` is on, None for no reference. A success with no rewrite
    to make carries as `sha` the head the branch stands on, or None where
    `SQUASH_ON_APPROVAL=off` left it unread; a refusal ahead of the rewrite
    leaves the branch unrewritten too, and is a failure. A failure while the
    issue still claims a collapse has its `standing` read off the checkout and
    the head that claim records.
    """
    outcome = _squashed_or_resumed(gate, branch, pr_number)
    if outcome.error and late_collapse_state._claims_a_collapse(gate.state):
        recorded = late_collapse_state._recorded_collapse(gate.state)
        location = standing._where_the_branch_stands(gate.worktree, recorded.head if recorded else None)
        return replace(outcome, standing=location)
    return outcome


def _squashed_or_resumed(
    gate: _Gate, branch: str, pr_number: int | None,
) -> models._SquashOutcome:
    """Finish a collapse this issue began, or make one out of what is here.

    `SQUASH_ON_APPROVAL` decides only the second. So the record is asked first
    and the switch second, and an issue with nothing recorded costs an install
    with it off no probe, no reading, and no write.

    Whether one was CLAIMED when this call began is remembered, because the
    recovery may drop it on the way past, and a branch handed back unrewritten
    owes a reading of its publication only where one was (`_handed_back`).
    """
    claimed = late_collapse_state._claims_a_collapse(gate.state)
    if not config.SQUASH_ON_APPROVAL and not claimed:
        return models._SquashOutcome(success=True)
    try:
        plan = planning._prepare_squash(
            gate.spec, gate.worktree, gate.issue,
            pr_number if config.PR_REF_IN_SUBJECT else None,
        )
    except planning._SquashPreparationError as error:
        return models._SquashOutcome(error=str(error))
    resumed = squash_publication._resumed_squash(gate, branch, plan)
    if resumed is not None:
        return resumed
    if plan.rewrites and config.SQUASH_ON_APPROVAL:
        return _rewrites_the_branch(gate, branch, plan)
    return _handed_back(gate, plan, claimed)


def _handed_back(
    gate: _Gate, plan: planning._SquashPlan, claimed: bool,
) -> models._SquashOutcome:
    """The branch this call will not rewrite, once a record is off it.

    A branch that never CLAIMED a collapse is handed back unread. One that did
    owes the entry whatever `DECOMPOSE` is set to
    (`late_rewrite._proved_publication`), and the checkout is proved again behind it.

    The drop itself stands whichever way that reading goes: the branch still
    carries every commit the record counted, so nothing was collapsed and the
    record is stale however the remote has moved.
    """
    handed = models._SquashOutcome(success=True, sha=plan.original_head)
    if not claimed:
        return handed
    entry = late_rewrite._proved_publication(
        gate, plan.original_head,
    )
    if not entry.is_frozen:
        return models._SquashOutcome(error=entry.refusal)
    return _moved_under_the_reading(gate, plan) or handed


def _moved_under_the_reading(
    gate: _Gate, plan: planning._SquashPlan,
) -> models._SquashOutcome | None:
    """Refuse a checkout not proved the planned one once the publication was read; None where it is.

    A tree that went dirty leaves the approved commits at the head this
    plan was taken over, and a head that moved has not been shown to leave
    them anywhere this call can name.
    """
    unmoved, refusal = _still_the_planned_checkout(gate, plan.original_head)
    if not refusal:
        return None
    return models._SquashOutcome(
        error=_MOVED_UNDER_THE_READING.format(refusal=refusal),
        standing=(
            models.BRANCH_INTACT if unmoved else models.BRANCH_UNKNOWN
        ),
    )


def _still_the_planned_checkout(gate: _Gate, planned: str) -> tuple[bool, str]:
    """Whether the worktree still stands on the head a plan was taken over, and why it is not the one planned, or "".

    A plan is about a head AND a tree, and the tree's status is read only where
    the head is proved to be the planned one. True beside a reason is that head
    under a tree not proven clean.
    """
    proved = measurement_commits._prove_candidate_commit(gate.worktree, _HEAD)
    unmoved = proved.is_frozen and proved.sha == planned
    if unmoved and _worktree_status._worktree_status(
        gate.worktree,
    ).is_clean:
        return True, ""
    if unmoved:
        return True, _DIRTIED_UNDER_THE_RECORD
    return False, _MOVED_UNDER_THE_RECORD.format(
        planned=planned, head=proved.sha or "an unreadable head",
    )


def _rewrites_the_branch(
    gate: _Gate, branch: str, plan: planning._SquashPlan,
) -> models._SquashOutcome:
    """Enter the publication, say what the rewrite is, and then make it.

    The record goes down behind the entry, because a write spent ahead of it would
    be spent on publications the entry refuses. A record not shown to have landed
    stops the squash with the approved commits left where they are. The checkout
    is proved again behind that write (`_raced_the_record`), and `rewrite` raises
    `naming.BranchRefused`, the record left standing, where it is no longer the
    issue's own.
    """
    entry = late_rewrite._entered_rewrite(gate, plan.original_head)
    if not entry.is_frozen:
        return models._SquashOutcome(error=entry.refusal)
    unrecorded = late_collapse_state._records_the_collapse(
        gate,
        head=plan.original_head,
        base_sha=plan.base_sha,
        count=plan.count,
    )
    if unrecorded:
        return models._SquashOutcome(
            error=_UNRECORDED_COLLAPSE.format(refusal=unrecorded),
        )
    raced = _raced_the_record(gate, plan)
    if raced is not None:
        return raced
    return squash_publication._rewrite_and_publish(gate, branch, plan, entry)


def _raced_the_record(
    gate: _Gate, plan: planning._SquashPlan,
) -> models._SquashOutcome | None:
    """Refuse a checkout not proved the planned one once its terms are recorded; None where it is.

    The record's drop is staged with the refusal: nothing was rewritten, so what it
    describes did not happen, and left standing it would send the next tick's
    recovery at a branch no squash touched. Where the approved commits stand is
    answered as `_moved_under_the_reading` answers it.
    """
    unmoved, refusal = _still_the_planned_checkout(gate, plan.original_head)
    if not refusal:
        return None
    late_collapse_state._forgets_the_collapse(gate.state)
    return models._SquashOutcome(
        error=_RACED_THE_RECORD.format(refusal=refusal),
        standing=(
            models.BRANCH_INTACT if unmoved else models.BRANCH_UNKNOWN
        ),
    )
