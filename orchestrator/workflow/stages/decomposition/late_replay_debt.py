# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The report a taken-over auto-rebase replay leaves its pull request owing once the settlement publishes it.

Why the claim is owed, what proves it, and the park a full pinned comment
takes are in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

import copy
import logging

from orchestrator.git.base_sync import state as _base_sync_state
from orchestrator.git.worktrees import naming as _naming
from orchestrator.github import pinned_state as _pinned_state
from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    report_record_state as _report_record_state,
    report_rewrite_debt as _rewrite_debt,
    report_rewrite_room as _rewrite_room,
)
from orchestrator.workflow.late_split import models as _late_models, state as _late_state
from orchestrator.workflow.stages.decomposition import (
    late_notice as _late_notice,
    late_outcome as _late_outcome,
    late_park_state as _late_park_state,
    late_parks as _late_parks,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.implementing import late_publication_state as _late_publication_state

log = logging.getLogger("orchestrator.workflow")

_UNRECORDED_PARK = (
    "this issue's adjudicated candidate `{replay}` -- the orchestrator's auto "
    "rebase of `{replaced}` -- is published on pull request #{pr}, and the "
    "report debt that head is owed does not fit on this issue's pinned state "
    "comment. Handed back without it, the reviewer would be handed the report "
    "of the head it replaced, so the issue is still under adjudication with "
    "the push kept. Remove records this issue no longer needs from the pinned "
    "state comment and the next tick records the debt and finishes the "
    "settlement, without pushing again or re-running any agent."
)


def _records_the_replay_debt(context: _LateContext) -> bool:
    """Write a published taken-over replay's report debt and its spent rounds put back; False where it parked.

    The write is attempted and its answer is not checked.

    True, with nothing written, for every candidate the generation did not
    take over from an auto rebase, for a receipt that does not prove its
    publication, and for a debt and rounds already recorded. A standing claim
    the replay cannot be carried onto has the rounds put back alone.
    """
    if not context.generation.publication.replayed_as(context.generation.candidate_sha):
        return True
    rewrite = _published_replay(context)
    if rewrite is None:
        log.warning(
            "issue=#%d the code-publication receipt does not prove the taken-over replay %s "
            "published; recording no report debt for it",
            context.issue.number, context.generation.candidate_sha,
        )
        return True
    standing = _recorded(context.state)
    carried = _rewrite_debt.records_rewrite(context.state, rewrite)
    if not carried and _rewrite_room.outgrows_the_comment(context.state, rewrite):
        return _parked_for_room(context, rewrite)
    if context.state.get(_base_sync_state._REVIEW_ROUND):
        context.state.set(_base_sync_state._REVIEW_ROUND, 0)
    if _recorded(context.state) != standing:
        _late_park_state._persist(context)
    if carried:
        log.info(
            "issue=#%d PR #%d stands on the taken-over replay %.8s of %.8s; it is owed a report of that head",
            context.issue.number, rewrite.pr_number, rewrite.rewritten_head, rewrite.previous_head,
        )
    else:
        log.warning(
            "issue=#%d the report debt standing on PR #%d cannot be carried onto the taken-over replay %s; "
            "leaving it as it is",
            context.issue.number, rewrite.pr_number, rewrite.rewritten_head,
        )
    return True


def _recorded(state: _pinned_state.PinnedState) -> tuple:
    """What a published replay settles on the comment: the report debt standing, and the rounds the reviewer spent."""
    return state.get(_rewrite_debt.REWRITE_DEBT), state.get(_base_sync_state._REVIEW_ROUND)


def _published_replay(context: _LateContext) -> _rewrite_debt.RewriteDebt | None:
    """The rewrite the receipt proves the settlement published as the replay, or None.

    The receipt has to name the replay pushed from the head the generation
    froze onto the pull request it froze, which is what both the settlement's
    own push and the retry after a landed one record. The branch is the one
    the settlement pushed, resolved as every push of this issue resolves it.
    """
    generation = context.generation
    publication = generation.publication
    published = _late_publication_state._publication_from(
        context.state, publication.published_sha, publication.published_pr_number,
    )
    if published != generation.candidate_sha:
        return None
    return _rewrite_debt.RewriteDebt(
        pr_number=publication.published_pr_number,
        branch=_naming._resolve_branch_name(context.state, context.spec, context.issue.number),
        previous_head=publication.published_sha,
        rewritten_head=generation.candidate_sha,
    )


def _parked_for_room(context: _LateContext, rewrite: _rewrite_debt.RewriteDebt) -> bool:
    """Hold the handoff for a proved debt the pinned comment has no room for; always False.

    Parked for the room where the park fits the comment, and held with nothing
    posted or written where it does not: a write past what GitHub holds would
    fail after the notice it follows, while the comment as it stands already
    carries everything the next tick asks again from.
    """
    log.error(
        "issue=#%d published the taken-over replay %s on PR #%d and the report debt it is owed does not "
        "fit on the pinned state comment; holding the settlement",
        context.issue.number, rewrite.rewritten_head, rewrite.pr_number,
    )
    _late_outcome._emit_failure(context, _late_models.LateFailure.PR_RECONCILE_FAILED)
    if not _the_park_fits(context):
        log.error(
            "issue=#%d has no room on the pinned state comment for the park that would ask for room either; "
            "posting and writing nothing, so the next tick asks again",
            context.issue.number,
        )
        return False
    _late_parks._park(
        context,
        _UNRECORDED_PARK.format(
            replay=rewrite.rewritten_head, replaced=rewrite.previous_head, pr=rewrite.pr_number,
        ),
        reason=_late_park_state.PARK_PR_UNRECONCILED,
    )
    return False


def _the_park_fits(context: _LateContext) -> bool:
    """Whether the room park, and the notice it posts, keep the pinned comment within what GitHub holds.

    Measured on the comment its writes produce at their widest: the
    generation as it is written, the park's flags, and the entry its notice
    adds to the ledger of this orchestrator's comments beside the watermark it
    moves, both at the widest id a comment is recorded at. The sentence the
    park owes is left out, as the write behind its delivery leaves it out: the
    notice owner keeps that obligation only where it fits beside the flags
    (`late_notice._owe_notice`) and drops it once the sentence is posted.
    """
    measured = _pinned_state.PinnedState(state_data=copy.deepcopy(context.state.state_data))
    _late_state.write_late_generation(measured, context.generation)
    measured.state_data.pop(_late_notice.PARK_NOTICE, None)
    measured.set(_late_park_state._AWAITING_HUMAN, True)
    measured.set(_late_park_state._PARK_REASON, _late_park_state.PARK_PR_UNRECONCILED)
    _comments._reserve_comment_slot(measured, _pinned_values.MAX_RECORDED_NUMBER)
    measured.set(_late_park_state._LAST_ACTION_COMMENT_ID, _pinned_values.MAX_RECORDED_NUMBER)
    return _report_record_state.fits_the_comment(measured.state_data)
