# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The refusals that stand between a finished rebase and its force-push.

Three of them ask for the guarded rollback to the head the push is leased
against, and `persistence._reset_clear_and_park` says when it
resets and parks. Going on past any of them would leave the reviewer voting on
a tree the PR does not have, and a park is what stops the same tick's stage
handlers from reading the rewritten HEAD. The no-op exit is the one that is not
a failure: nothing moved, so only the attempt's own record has to be dropped.

The failure modes, and the reasons they park under, are in
`docs/state-machine.md#base-refresh` ("Base refresh").
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.workflow.auto_rebase import attempts, persistence
from orchestrator.workflow.auto_rebase.models import _AutoRebaseContext
from orchestrator.workflow.auto_rebase.state import (
    _REASON_AUTO_BASE_REBASE_FAILED,
    _REASON_AUTO_BASE_REBASE_PUSH_FAILED,
)

log = logging.getLogger("orchestrator.base_sync")


def _park_unreadable_post_rebase_head(
    context: _AutoRebaseContext,
    before_sha: str,
) -> None:
    """Ask for the guarded rollback to the pre-rebase head when the rebased HEAD cannot be read."""
    log.error(
        "issue=#%d cannot read local HEAD after auto base rebase; "
        "resetting to pre-rebase SHA and parking awaiting human",
        context.issue.number,
    )
    spec = context.spec
    persistence._reset_clear_and_park(
        context,
        before_sha,
        message=(
            f"{config.HITL_MENTIONS} PR #{context.pr_number} is "
            f"{context.behind} commit(s) behind "
            f"`{spec.remote_name}/{spec.base_branch}`. "
            "The auto rebase ran but the orchestrator could not "
            "read local `HEAD` afterwards. Inspect the "
            "worktree's git state and reply on this issue with "
            "anything to retry."
        ),
        reason=_REASON_AUTO_BASE_REBASE_FAILED,
    )


def _finish_noop_auto_rebase(context: _AutoRebaseContext) -> None:
    """Drop the attempt's record when the rebase leaves HEAD unchanged."""
    log.info(
        "issue=#%d base rebase was a no-op despite %d commit(s) "
        "behind %s/%s; leaving label alone",
        context.issue.number,
        context.behind,
        context.spec.remote_name,
        context.spec.base_branch,
    )
    attempts._clears_the_attempt(context.state)
    context.gh.write_pinned_state(context.issue, context.state)


def _park_dirty_auto_rebase(
    context: _AutoRebaseContext,
    before_sha: str,
    dirty_files: list[str],
) -> None:
    """Ask for the guarded rollback rather than publish a rebase whose status read names `dirty_files`."""
    log.warning(
        "issue=#%d worktree has %d uncommitted change(s) after "
        "auto base rebase; resetting HEAD and parking awaiting human",
        context.issue.number,
        len(dirty_files),
    )
    spec = context.spec
    persistence._reset_clear_and_park(
        context,
        before_sha,
        message=(
            f"{config.HITL_MENTIONS} PR #{context.pr_number} is "
            f"{context.behind} commit(s) behind "
            f"`{spec.remote_name}/{spec.base_branch}` "
            "and the auto rebase landed cleanly but left "
            f"{len(dirty_files)} uncommitted change(s) on the worktree. "
            "Investigate the smudge filter / "
            "hook / external race that produced the dirty tree, "
            "then reply on this issue with anything to retry."
        ),
        reason="auto_base_rebase_dirty",
        clean=True,
    )


def _park_failed_auto_rebase_push(
    context: _AutoRebaseContext,
    before_sha: str,
    branch: str,
) -> None:
    """Ask for the guarded rollback after a publication nobody could show landed.

    A candidate the git owner refused for what moved since it was read, a
    force-with-lease rejection, and a push failure whose remote could not be
    read again all leave nothing showing the rewrite on the pull request, so
    each asks for the same rollback.
    """
    spec = context.spec
    before_short = (before_sha or "")[:8]
    persistence._reset_clear_and_park(
        context,
        before_sha,
        message=(
            f"{config.HITL_MENTIONS} PR #{context.pr_number} is "
            f"{context.behind} commit(s) behind "
            f"`{spec.remote_name}/{spec.base_branch}`; "
            "the orchestrator rebased the worktree cleanly but pushing "
            "the rewritten branch (`--force-with-lease` against "
            f"`{before_short}`) failed. Most likely the PR branch "
            "was updated out-of-band; investigate the remote "
            f"`{branch}` and reply on this issue with anything once "
            "the branch is ready for the orchestrator to re-attempt "
            "the auto-rebase on the next polling tick."
        ),
        reason=_REASON_AUTO_BASE_REBASE_PUSH_FAILED,
    )
    log.warning(
        "issue=#%d auto base rebase pushed nothing (lease rejection "
        "or push failure); local HEAD reset and issue parked awaiting "
        "human so the in_review / fixing / validating / documenting "
        "handlers do not process the issue on a behind-base PR head "
        "this tick",
        context.issue.number,
    )
