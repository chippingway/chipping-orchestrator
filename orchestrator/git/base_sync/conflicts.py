# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Handing a genuinely conflicted auto-rebase to the stage that resolves it.

The pinned state is written once, behind the relabel, so the seeded round
counter, the drop of what the last episode left, and whatever else the tick
staged land together or not at all. When a rebase takes this route is in
`docs/state-machine.md#base-refresh` ("Base refresh").
"""
from __future__ import annotations

from orchestrator.git.base_sync.handed_claim import _CONFLICT_HANDED_SHA
from orchestrator.git.base_sync.models import _ConflictRouteContext
from orchestrator.git.base_sync.state import (
    _CONFLICT_RESUME_KEYS,
    log,
)
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.state import WorkflowLabel, stage_name


def _post_conflict_route_notice(context: _ConflictRouteContext) -> None:
    """Announce the conflicted rebase on the PR, best effort."""
    from orchestrator.workflow.engine import comments as _comments
    spec = context.spec
    base_ref = f"{spec.remote_name}/{spec.base_branch}"
    try:
        _comments._post_pr_comment(
            context.gh, context.pr_number, context.state,
            f":mag: PR is {context.behind} commit(s) behind "
            f"`{base_ref}` and the auto "
            f"rebase left {len(context.conflicted_files)} conflicted file(s); "
            "orchestrator is attempting auto-resolution via the dev "
            f"agent (label: `{WorkflowLabel.RESOLVING_CONFLICT}`).",
        )
    except Exception:  # noqa: BLE001 - the PR notice is best effort at the GitHub boundary
        log.exception(
            "issue=#%s could not post auto-rebase notice to PR #%s",
            context.issue.number, context.pr_number,
        )


def _emit_conflict_route_event(context: _ConflictRouteContext) -> None:
    """Emit the `conflict_round` "entered" record for this route."""
    context.gh.emit_event(
        "conflict_round",
        issue_number=context.issue.number,
        stage=stage_name(context.label),
        pr_number=context.pr_number,
        sha=context.pr_head_sha or None,
        action="entered",
        conflict_round=int(context.state.get(_pinned_keys.CONFLICT_ROUND) or 0),
        review_round=int(context.state.get(_pinned_keys.REVIEW_ROUND) or 0),
        retry_count=context.state.get(_pinned_keys.RETRY_COUNT),
    )


def _route_pr_worktree_to_resolving_conflict(
    context: _ConflictRouteContext,
) -> None:
    """Relabel a PR-having issue to `resolving_conflict` for real conflicts.

    Attempts the notice on the PR and emits the `conflict_round` "entered" event
    ahead of the relabel, whether or not the notice was posted.

    `context.pr_head_sha` is the PR head the caller read for the rebase it
    attempted. That event carries it as its `sha`, or no `sha` where it is empty.
    """
    # Seeded only when absent, so a re-entry preserves the cap counter and a
    # perpetually-stuck PR can't ping-pong between handlers indefinitely.
    if context.state.get(_pinned_keys.CONFLICT_ROUND) is None:
        context.state.set(_pinned_keys.CONFLICT_ROUND, 0)
    # Both are the last episode's. A head its counted round handed on would hand
    # the conflicted head straight back to review, and the publication record a
    # body edit's resume left would park a report of this episode as the account
    # of a commit it never described.
    for spent in (_CONFLICT_HANDED_SHA, *_CONFLICT_RESUME_KEYS):
        if context.state.get(spent) is not None:
            context.state.set(spent, None)

    _post_conflict_route_notice(context)
    log.info(
        "issue=#%d behind %s/%s by %d commit(s) with %d conflicted "
        "file(s); routing %r -> resolving_conflict so the handler "
        "drives the dev agent",
        context.issue.number,
        context.spec.remote_name,
        context.spec.base_branch,
        context.behind,
        len(context.conflicted_files),
        context.label,
    )
    _emit_conflict_route_event(context)
    context.gh.set_workflow_label(
        context.issue,
        WorkflowLabel.RESOLVING_CONFLICT,
    )
    context.gh.write_pinned_state(context.issue, context.state)
