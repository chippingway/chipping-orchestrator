# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The push an accepted candidate earns, and the checkout it is handed on with.

Only a verdict taken PAST publication owes a push here; a pre-publication
verdict pushes nothing, and neither does a retry finishing a settlement whose
push already landed. The checkout is proved on the road out rather than inside
the push, so that retry has it proved as well. Why the push is this tick's,
and why the checkout is proved again last, are in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

import logging

from orchestrator.git.worktrees import (
    creation as _worktree_creation,
    naming as _naming,
    paths as _worktree_paths,
)
from orchestrator.workflow.late_split.models import LateFailure
from orchestrator.workflow.stages.decomposition import (
    late_outcome as _late_outcome,
    late_park_state as _late_park_state,
    late_parks as _late_parks,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.implementing import (
    late_accepted as _late_accepted,
    late_records as _late_records,
)

log = logging.getLogger("orchestrator.workflow")

_ACCEPTED_PUSH_FAILED_PARK = (
    "this issue's committed candidate was adjudicated as one coherent change, "
    "but it could not be pushed onto the pull request it was measured against "
    "-- so the issue is still under adjudication and nothing has moved. The "
    "verdict is recorded: the next tick pushes the same commit against the "
    "same head, without re-running any agent. A push refused here is usually "
    "the lease doing its job, which means something landed on that pull "
    "request while the adjudication was open."
)

_UNPROVED_CHECKOUT_PARK = (
    "this issue's committed candidate was adjudicated as one coherent change "
    "and `{candidate}` is on the pull request it was measured against, but "
    "the checkout it was accepted from is not standing cleanly on that commit "
    "any more -- so the issue is still under adjudication and the stage it "
    "came from has not been handed the worktree. Every stage past this one "
    "works from that checkout, so one carrying loose edits or an unmeasured "
    "descendant would reach a review, a squash, and a merge with nobody "
    "having read it. Put the worktree back on that commit with a clean "
    "tree and the next tick finishes the settlement, without re-running any "
    "agent."
)


def _pushed_where_it_was_measured(context: _LateContext) -> bool:
    """Put an accepted post-publication candidate on its pull request.

    A pre-publication verdict pushes and proves nothing here. A retry whose
    push already landed pushes nothing again, and the checkout is proved
    last on both post-publication roads.
    """
    if not context.generation.publication.is_complete:
        return True
    worktree = _worktree_paths._worktree_path(
        context.spec, context.issue.number,
    )
    if not context.already_published and not _accepted_push_landed(
        context, worktree,
    ):
        return False
    return _proved_before_the_handoff(context, worktree)


def _accepted_push_landed(context: _LateContext, worktree) -> bool:
    """Put the accepted commit on its pull request, or park for the retry.

    A push that did not land leaves the label on the adjudication: the
    exemption and the approval are already durable, so the retry asks for the
    same commit against the same head and settles from there.
    """
    if worktree.exists() and _late_accepted._publishes_approved(
        _late_records._gate(
            context.gh, context.spec, context.issue, context.state, worktree,
        ),
        _naming._resolve_branch_name(
            context.state, context.spec, context.issue.number,
        ),
    ):
        return True
    log.error(
        "issue=#%d could not publish the accepted candidate %s onto PR #%d; "
        "leaving it under adjudication for the retry",
        context.issue.number, context.generation.candidate_sha,
        context.generation.publication.published_pr_number,
    )
    _late_outcome._emit_failure(context, LateFailure.PR_RECONCILE_FAILED)
    _late_parks._park(
        context, _ACCEPTED_PUSH_FAILED_PARK,
        reason=_late_park_state.PARK_PR_UNRECONCILED,
    )
    return False


def _proven_before_the_label(context: _LateContext) -> None:
    """Prove a published candidate's checkout the issue's own again, immediately before its label moves.

    The handoff's own proof (`_proved_before_the_handoff`) comes ahead of the
    writes behind it -- the report debt a taken-over replay leaves among them
    -- and each is a window a tree can be switched in. So it is asked again
    last, and `naming.BranchRefused` leaves the label on the adjudication,
    the generation live, and the receipt the push landed standing. A
    pre-publication verdict has no checkout this settlement proved, and its
    handback to `implementing` asks for one on its own terms.
    """
    if context.generation.publication.is_complete:
        _worktree_creation._proven_checkout(
            context.spec, context.issue.number, _worktree_paths._worktree_path(context.spec, context.issue.number),
        )


def _proved_before_the_handoff(context: _LateContext, worktree) -> bool:
    """Refuse the handoff where the checkout is not what the verdict accepted.

    The publication stands and the handoff stops: the generation stays live
    and the label stays on the adjudication.

    Reached with a checkout in hand on both roads: a push is made from one or
    not at all, and a recorded verdict is refused for a missing worktree well
    before it is settled.

    The checkout is proven the issue's own first (`creation._proven_checkout`),
    since a tree switched onto the flat branch at the accepted commit stands
    on it cleanly: it raises `naming.BranchRefused` with nothing parked, and
    the label and the generation left on the adjudication.
    """
    _worktree_creation._proven_checkout(context.spec, context.issue.number, worktree)
    if _late_accepted._standing_on(
        worktree, context.generation.candidate_sha,
    ):
        return True
    _late_outcome._emit_failure(context, LateFailure.PR_RECONCILE_FAILED)
    _late_parks._park(
        context,
        _UNPROVED_CHECKOUT_PARK.format(
            candidate=context.generation.candidate_sha,
        ),
        reason=_late_park_state.PARK_PR_UNRECONCILED,
    )
    return False
