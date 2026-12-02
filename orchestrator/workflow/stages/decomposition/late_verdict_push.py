# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The push an accepted candidate earns, and the checkout it is handed on with.

Only a verdict taken PAST publication owes a push here, and the reason it is
made on this tick rather than by the stage the issue continues at is that only
this tick still holds the evidence. The verdict was taken against one pull
request standing on one head, the reconciliation ahead of this proved both are
still what they were, and the retirement behind it takes the record that said
so away. The stage resumed afterwards has its own completion to finish and no
way to re-derive any of that -- and two of the five have no publication seam a
resumed tick would even reach. So the branch is put where the verdict said it
may go, named against the accepted commit and pinned to the head the reading
was taken over, and the stage picks up from a pull request that carries it.

A pre-publication verdict pushes nothing: its candidate has no pull request
yet, and the ordinary `implementing` publication it is handed back to is what
opens one. Neither does a retry finishing a settlement whose push already
landed -- the pull request is standing on the accepted candidate, and what is
left to finish is the receipt that push may not have written (recorded beside
the dropped approval), the label, and the retirement.

Both of those still owe the CHECKOUT, which is why the proof is on the road out
rather than inside the push. What the verdict licensed is one commit, and the
worktree it was accepted from is writable through the whole adjudication,
through the push itself, and through the tick that died between a landed push
and the retry that finds it. The proof first holds that worktree to the issue's
own branch, since one switched onto the flat branch at the accepted commit
stands on it cleanly.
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
    late_park_delivery as _late_park_delivery,
    late_park_state as _late_park_state,
    late_parks as _late_parks,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.implementing import (
    late_accepted as _late_accepted,
    late_approval_reading,
    late_fix_report,
    late_fix_report_records,
    late_gate_models as _late_gate_models,
)
from orchestrator.workflow.state import WorkflowLabel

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

_MISSING_REPORT_PARK = (
    "Size approval for `{candidate}` is recorded. Adjudication is waiting for the developer report "
    "describing that commit. Restore its report in the pinned workflow state and clear "
    "`developer_report_unreported_work` once the report is in place. The next poll resumes publication."
)


def _reported_after_publication(context: _LateContext, branch: str) -> bool:
    """Keep the approval until the report describes the fix already on the pull request.

    The receipt this retry records retires the approval, so the report is
    held here to what the push itself would have been held to: its record
    has to describe the accepted commit, and a VERIFIED report has to read at
    its location as its settlement will read it
    (`late_fix_report_records.verified_report_stands`). One gone, edited, or
    written by an author this deployment refuses parks for its repair with
    the approval kept; a reading that did not return holds the settlement for
    the next poll, with nothing parked.
    """
    generation = context.generation
    if generation.publication.source_stage != WorkflowLabel.FIXING:
        return True
    # A recorded receipt has already retired the approval. Its report may have settled on the PR.
    approval = late_approval_reading._approved_commit(context.state)
    if approval != generation.candidate_sha or not late_approval_reading.report_required(context.state):
        return True
    stands = late_fix_report.describes_candidate(
        context.state, context.spec.slug, branch, generation.candidate_sha,
    ) and late_fix_report_records.verified_report_stands(context.gh, context.issue, context.state)
    if stands is False:
        _park_for_report(context)
    return bool(stands)


def _park_for_report(context: _LateContext) -> None:
    """Park the adjudication for the accepted fix's report, through the strict approval checkpoint.

    The park lands only over the pinned comment this tick read
    (`late_park_state._checkpointed`): a report a maintainer restored while
    it was being written is not written over, and the next poll acts on it.
    Its notice is said only behind a park that landed.
    """
    _late_parks._stage_park(
        context, _MISSING_REPORT_PARK.format(candidate=context.generation.candidate_sha),
        reason=_late_park_state.PARK_FIX_REPORT,
    )
    if _late_park_state._checkpointed(context):
        _late_park_delivery._release_staged_park(context)


def _pushed_where_it_was_measured(context: _LateContext) -> bool:
    """Put an accepted post-publication candidate on its pull request.

    The push belongs HERE rather than to the stage the issue continues at,
    and the reason is that only this tick still holds the evidence. The
    verdict was taken against one pull request standing on one head; the
    reconciliation a moment ago proved both are still what they were; and the
    retirement behind this takes the record that said so away. The stage
    resumed behind this one has its own work to finish and no way to re-derive
    any of that -- and two of the five have no publication seam a resumed tick
    would even reach.

    So the branch is put where the verdict said it may go, and the stage picks
    up from a pull request that carries the commit. A push that did not land
    parks with the label still on the adjudication: the exemption and the
    approval are already durable, so the retry asks for the same commit
    against the same head and settles from there.

    A pre-publication verdict pushes nothing here. Its candidate has no pull
    request yet, and the `implementing` publication it is handed back to is
    what opens one. Neither does a retry finishing a settlement whose push
    already landed: the reconciliation above found the pull request standing
    on the accepted candidate, so what is left to finish is the receipt, the
    label, and the retirement, not a second push of a commit that is already
    there.

    Both of those still owe the checkout, which is why the proof below is on
    the road out rather than inside the push: what the verdict licensed is one
    commit, and the worktree it was accepted from is writable through the
    whole adjudication, through the push itself, and through the tick that
    died between a landed push and this retry.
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
    if not _proved_before_the_handoff(context, worktree):
        return False
    if _late_park_state._stands_for(context, _late_park_state.PARK_FIX_REPORT):
        _late_parks._answer_park(context)
        _late_park_state._persist(context)
    return True


def _accepted_push_landed(context: _LateContext, worktree) -> bool:
    """Put the accepted commit on its pull request, or park for the retry.

    A push that did not land leaves the label on the adjudication: the
    exemption and the approval are already durable, so the retry asks for the
    same commit against the same head and settles from there.
    """
    if worktree.exists():
        gate = _late_gate_models._Gate(
            context.gh, context.spec, context.issue, context.state, worktree,
            review_fix=context.generation.publication.source_stage == WorkflowLabel.FIXING,
        )
        branch = _naming._resolve_branch_name(context.state, context.spec, context.issue.number)
        published = _late_accepted._publishes_approved(gate, branch)
        if published.needs_report:
            _park_for_report(context)
        if published.held:
            return False
        if published.landed:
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

    The last thing this settlement owns is the worktree, and the two ticks
    that reach here have left it unwatched for different stretches: the one
    that pushes leaves it writable across the push, the pull-request read, and
    the label; the one finishing an interrupted settlement has left it
    writable since a previous process died. Either way what a human accepted
    is one commit with nothing loose beside it, and every stage the label is
    about to hand this issue to works from the CHECKOUT -- the reviewer reads
    a head ahead of the pushed branch as unpublished work, the squash rewrites
    what is on it, the docs pass commits on top.

    So the publication stands and the handoff stops. The branch carries the
    accepted commit either way, the generation stays live and the label stays
    on the adjudication, and a tick taken once the worktree is back on that
    commit finds the pull request already standing on it and finishes from
    there -- no second push, no agent re-run.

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
