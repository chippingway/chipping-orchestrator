# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a reviewer's change request freezes before its developer is launched, for the capture of that run.

The requirements the road freezes are the baseline the
issue records, the revision the round's report is stamped with where no
capture holds it.

The reviewer's findings are a comment this orchestrator posted, so the road
settles no watermark and records no delivered stretch for them. What the
capture keeps, and how a later tick finishes it, is in
`docs/state-machine.md#pinned-state` ("The captured-completion recovery").
"""
from __future__ import annotations

from orchestrator.git.worktrees import naming as _naming
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    completion_frozen as _frozen,
    completion_records as _records,
    completion_routes as _routes,
)
from orchestrator.workflow.stages.implementing.completion_roads import CompletionRoad, RoadCheckout
from orchestrator.workflow.stages.validating import models as _models
from orchestrator.workflow.state import WorkflowLabel

FROZEN = (_pinned_keys.REVIEW_RETURNED_VERDICT, _pinned_keys.PR_NUMBER, _pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID)


def road(context: _models._RequestedChanges, before_sha: str, spends: tuple) -> CompletionRoad:
    """The road the developer `context` hands the request to is launched on, from `before_sha`.

    `spends` is the round settlement the round's report rides, frozen as the
    caller froze it for that report.
    """
    state = context.state
    baseline = state.get(_pinned_keys.USER_CONTENT_HASH)
    handoff = _records.CompletionHandoff(
        route=_routes.CompletionRoute.REQUESTED_CHANGES,
        origin=WorkflowLabel.FIXING,
        requirements_revision=baseline if isinstance(baseline, str) else "",
        spends=spends,
        frozen=_frozen.frozen_over_the_comment(state, FROZEN),
    )
    branch = _naming._resolve_branch_name(state, context.spec, context.issue.number)
    return CompletionRoad(handoff, RoadCheckout(context.wt, branch, before_sha))
