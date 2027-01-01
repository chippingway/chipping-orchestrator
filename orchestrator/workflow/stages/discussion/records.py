# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a finished publication writes down, and who is told about it.

Which write takes the records down, and what each one answers for, are in
`docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").
"""
from __future__ import annotations

import logging

from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.stages.discussion import (
    models as _models,
    plan_pr as _plan_pr,
    publication_parks as _publication_parks,
    settled_prs as _settled_prs,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")


def _record_landed_plan(
    run: _models._DiscussionRun, artifact: _models._PlanArtifact, plan_pr,
) -> None:
    """Finish a publication whose pull request already carries the commit.

    Nothing is pushed or opened, and without a session to name the pull request
    is neither edited nor recorded. The checkout is proven the issue's own ahead
    of the body's edit and again ahead of the records, and one that is not raises
    `naming.BranchRefused` with nothing recorded. A plan still open is parked for
    review, and one already decided is recorded with nothing said on the thread.
    """
    _worktree_creation._proven_checkout(run.spec, run.issue.number, artifact.worktree)
    if not _plan_pr._attributable_plan(run, artifact):
        return
    log.info(
        "issue=#%s plan %s is already on PR #%d (%s); recording it rather "
        "than publishing again", run.issue.number, artifact.plan_path,
        plan_pr.number, run.gh.pr_state(plan_pr),
    )
    _plan_pr._attribute_reused_pr(run, artifact, plan_pr)
    _worktree_creation._proven_checkout(run.spec, run.issue.number, artifact.worktree)
    _record_published_plan(run, artifact, plan_pr.number)
    if run.gh.pr_state(plan_pr) == _settled_prs._OPEN_PR_STATE:
        _publication_parks._park_published_plan(run, artifact, plan_pr.number)
        return
    run.state.set(_state._ROUND_OPEN, None)
    run.gh.write_pinned_state(run.issue, run.state)


def _record_published_plan(
    run: _models._DiscussionRun,
    artifact: _models._PlanArtifact,
    pr_number: int,
) -> None:
    """Stage the plan's path, branch and pull request, and the tip `artifact` was read at as its SHA and anchor.

    That tip is not read again here. It is the commit published where this
    stage just pushed it; a pull request adopted for a commit in flight may
    carry one the checkout did not stand on.

    Staged and not written: the caller's next write takes the records down
    together, so none is left without the others.
    """
    run.state.set(_state._PLAN_PATH, artifact.plan_path)
    run.state.set(_pinned_keys.BRANCH, artifact.branch)
    run.state.set(_pinned_keys.PR_NUMBER, pr_number)
    run.state.set(_state._PLAN_SHA, artifact.head_sha)
    run.state.set(_state._ROUND_BRANCH, artifact.branch)
    run.state.set(_state._ROUND_SHA, artifact.head_sha)
    run.state.set(_state._PUBLISHING_SHA, None)
    log.info(
        "issue=#%s published plan %s as PR #%d on %s",
        run.issue.number, artifact.plan_path, pr_number, artifact.branch,
    )
