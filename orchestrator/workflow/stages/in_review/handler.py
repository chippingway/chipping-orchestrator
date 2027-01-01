# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One in_review tick, in the order its questions have to be asked.

The fresh-feedback scan comes before the drift check, and the order is load
bearing rather than stylistic. Feedback written on the issue thread can move
`user_content_hash` as a body edit does (`engine/content_hash` says which
comments it covers), and asking drift first would then resume the dev over a
comment `fixing` is owed.

What each question reads and where it sends the issue is in
`docs/state-machine.md#_handle_in_review-label-in_review` ("`_handle_in_review`").
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    guards as _guards,
    record_admission as _record_admission,
    terminals as _terminals,
)
from orchestrator.workflow.stages.in_review import (
    drift as _drift,
    feedback as _feedback,
    merge_gate as _merge_gate,
    models as _models,
)
from orchestrator.workflow.state import WorkflowLabel


def _park_missing_pr_number(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> None:
    """Park a manually-relabeled in_review issue that has no pinned `pr_number`.
    We don't infer the PR -- park, unless a park already stands, and let the
    human relabel back.
    """
    if state.get(_pinned_keys.AWAITING_HUMAN):
        return
    _guards._park_awaiting_human(
        gh, issue, state,
        # The two names the human has to type into GitHub are the labels
        # verbatim; the prose before them names the stage.
        f"{config.HITL_MENTIONS} `in_review` without a pinned `pr_number`; "
        "manual relabeling suspected. Set the workflow label back to "
        f"`{WorkflowLabel.VALIDATING}` (or `{WorkflowLabel.IMPLEMENTING}`) "
        "after fixing.",
        reason="missing_pr_number",
    )
    gh.write_pinned_state(issue, state)


def _handle_in_review(gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue) -> None:
    """Drive an in_review issue toward done / rejected, to `fixing` over fresh
    feedback, back to `validating`, or to a park or the ready ping. Humans drive
    the merge; nothing here makes one.
    """
    state = _record_admission.admitted_state(gh, issue)
    pr_number = state.get(_pinned_keys.PR_NUMBER)

    if pr_number is None:
        _park_missing_pr_number(gh, issue, state)
        return

    ctx = _models._InReviewContext(
        gh, spec, issue, state, gh.get_pr(int(pr_number)), pr_number,
    )

    if _terminals._drain_review_pr_terminals(
        gh, spec, issue, state, ctx.pr, stage="in_review",
    ):
        return

    if _drift._hands_a_stale_approval_back(ctx):
        return

    if _feedback._consume_fresh_feedback(ctx):
        return

    if _drift._handle_user_content_drift(ctx):
        return

    _merge_gate._handle_mergeable_gate(ctx)
