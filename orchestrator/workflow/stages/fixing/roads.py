# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the fixing stage's resume freezes before its launch, on the road its route names, for the capture of that run.

The validating route's resume (`pending_fix_at` unset) finishes the reviewer's
change request a parked round answered, so it is launched on that request's
road, as the direct round is (`validating/fix_road`). The in_review route's
answers a pull request's human feedback, and is launched on that feedback's.
The two roads differ in their route and in the records their handoff is frozen
over (`FROZEN`), and in nothing else.

Beside those records a road freezes what its settlement applies once the
report is handed on, none of which the run's output can say afterwards: the
requirements the run was handed, fingerprinted off the scan's one read as the
report is stamped; the batch its prompt delivered, as the pairs its settlement
advances the readers to (`feedback._consumed_delivery`), and nothing later on
any surface; and the round settlement the route owes, with the settled-round
mark the hand-back is bound by.

The park a resume answers is frozen on neither road: it is the one record the
resume itself moves, taken down when the run's report is handed on. It is held
at that write instead, the report recorded decided on its flags as the tick
read them (`reporting._PARK_FLAGS`), so a park recorded meanwhile -- a spent
run ledger's among them -- refuses the record and stands.

What a capture keeps is in `docs/state-machine.md#pinned-state`
(`developer_completion`), and what its recovery does with it in
`captured_fixes`.
"""
from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    completion_frozen as _frozen,
    completion_records as _records,
    completion_routes as _routes,
    delivery_fields as _delivery_fields,
    delivery_settlement as _delivery_settlement,
    report_records as _report_records,
    verification_records as _evidence_records,
)
from orchestrator.workflow.stages.fixing import (
    bookmarks as _bookmarks,
    feedback as _feedback,
    models as _models,
    reporting as _reporting,
)
from orchestrator.workflow.stages.implementing import late_gate_models as _late_gate_models
from orchestrator.workflow.stages.implementing.completion_roads import CompletionRoad, RoadCheckout
from orchestrator.workflow.state import WorkflowLabel

# The records each route's resume is decided on, frozen as the comment spells
# them at its launch, so a move of any of them since is another road's or a
# human's, and the run no longer the answer to it.
FROZEN: Mapping[_routes.CompletionRoute, tuple[str, ...]] = MappingProxyType({
    # The validating route's: the route, the reviewer's anchor a continue
    # replays, the pull request; the code-publication receipt naming the head
    # that pull request stands on, all three of its members, so a resume over
    # a commit an earlier run left unpushed is still admitted on that head
    # (`completion_frozen.published_over`); and the settled report and every
    # verification evidence record the reviewer's request was reviewed over --
    # the revision floor a later revision raises among them -- which no park
    # moves, and which moved since leave an answer to a review nobody is
    # asking about any more.
    _routes.CompletionRoute.REQUESTED_CHANGES: (
        _pinned_keys.PENDING_FIX_AT,
        _pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID,
        _pinned_keys.PR_NUMBER,
        _frozen.PUBLISHED_COMMIT,
        _frozen.PUBLISHED_LEASE,
        _frozen.PUBLISHED_PULL_REQUEST,
        _report_records.CURRENT_REPORT,
        _report_records.REPORT_HANDOFF,
        *_evidence_records.EVIDENCE_RECORDS,
    ),
    # The in_review route's: the route's stamp and the id lists of the batch
    # it bookmarked, which a continue rebuilds that batch from, the pull
    # request, the code-publication receipt whole, as above, and the readers
    # of the pull request's three surfaces, which the batch was read above.
    # The issue thread's reply boundary and delivered stretch are left out on
    # purpose, since a park's walk and a run grant's control move them over
    # nothing delivered while the capture waits, and the requirements
    # fingerprint already answers for that surface.
    _routes.CompletionRoute.PR_FEEDBACK: (
        _pinned_keys.PENDING_FIX_AT,
        *_bookmarks.BATCH_IDS,
        _pinned_keys.PR_NUMBER,
        _frozen.PUBLISHED_COMMIT,
        _frozen.PUBLISHED_LEASE,
        _frozen.PUBLISHED_PULL_REQUEST,
        _pinned_keys.PR_LAST_COMMENT_ID,
        _delivery_fields.PINNED_PR_LAST_REVIEW_COMMENT_ID,
        _delivery_fields.PINNED_PR_LAST_REVIEW_SUMMARY_ID,
    ),
})


def road(
    ctx: _models._FixingContext,
    delivered: _models._FixingFeedback,
    checkout: RoadCheckout,
    requirements: str,
    owed: _late_gate_models._Spends,
) -> CompletionRoad:
    """The road the resume over `delivered` is launched on: the change request's, or the in_review route's feedback's.

    `requirements` is the fingerprint the run is handed and its report
    stamped with, and `owed` the round settlement the route's report rides.
    """
    route = _routes.CompletionRoute.REQUESTED_CHANGES
    if ctx.state.get(_pinned_keys.PENDING_FIX_AT) is not None:
        route = _routes.CompletionRoute.PR_FEEDBACK
    return CompletionRoad(_records.CompletionHandoff(
        route=route,
        origin=WorkflowLabel.FIXING,
        requirements_revision=requirements,
        watermarks=_delivery_settlement.consumed_pairs(_feedback._consumed_delivery(ctx.state, delivered), ctx.state),
        spends=owed.fields + _reporting._SETTLES_THE_ROUND,
        frozen=_frozen.frozen_over_the_comment(ctx.state, FROZEN[route]),
    ), checkout)
