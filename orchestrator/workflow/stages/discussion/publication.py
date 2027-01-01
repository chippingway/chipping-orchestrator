# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Turning a confirmed design into a plan PR, in a re-runnable order.

A commit found merged, closed, or built on in a pull request is not pushed again,
and the marker's write comes before any push. What each step guards against, and
what a tick that died between two of them leaves, is in
`docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").
"""
from __future__ import annotations

import logging

from orchestrator.git import branch_transport as _branch_transport, push_questions as _push_questions
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.github import pull_request_reads as _pr_reads
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.stages.discussion import (
    artifact as _artifact,
    models as _models,
    plan_pr as _plan_pr,
    publication_parks as _publication_parks,
    records as _records,
    settled_prs as _settled_prs,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")


def _publish_plan_if_committed(
    run: _models._DiscussionRun,
) -> _models._PlanArtifact | None:
    """Publish the plan a round of this stage committed, or refuse it.

    `None` means the commit went to `_publish_plan`, whichever way that ended.
    Anything else comes back as the artifact that was refused, because what "a
    commit on this branch" means depends on where it was found, and the caller
    is the one that can say.
    """
    artifact = _artifact._plan_artifact(run)
    if not artifact.publishable:
        return artifact
    _publish_plan(run, artifact)
    return None


def _publish_plan(
    run: _models._DiscussionRun, artifact: _models._PlanArtifact,
) -> None:
    """Record the attempt, push, open or reuse the PR, and record the result.

    What is pushed is the SHA the artifact was read at, never `HEAD`, under a
    lease pinned to the tip the remote was observed at. A checkout no longer
    proven the issue's own raises `naming.BranchRefused`, with nothing pushed,
    opened, or recorded past that proof.
    """
    landed = _settled_prs._settled_plan_pr(run, artifact, artifact.head_sha)
    if landed is _pr_reads.PR_LOOKUP_UNREADABLE:
        _hold_unreadable_plan_pr(run, artifact)
        return
    if landed is not None:
        _records._record_landed_plan(run, artifact, landed)
        return
    if not _marked_publication(run, artifact):
        return
    lease = _permitted_lease(run, artifact)
    if lease is None:
        return
    _worktree_creation._proven_checkout(run.spec, run.issue.number, artifact.worktree)
    with _push_questions.asked_before_the_push(
        _worktree_creation._proven_checkout, run.spec, run.issue.number, artifact.worktree,
    ):
        pushed = _branch_transport._push_branch(
            run.spec,
            artifact.worktree,
            artifact.branch,
            force_with_lease=lease,
            revision=artifact.head_sha,
        )
    if not pushed:
        _publication_parks._park_failed_plan_push(run, artifact)
        return
    plan_pr = _plan_pr._reuse_or_open_plan_pr(run, artifact)
    _worktree_creation._proven_checkout(run.spec, run.issue.number, artifact.worktree)
    _records._record_published_plan(run, artifact, plan_pr.number)
    _publication_parks._park_published_plan(run, artifact, plan_pr.number)


def _marked_publication(
    run: _models._DiscussionRun, artifact: _models._PlanArtifact,
) -> bool:
    """Write the publication marker unless it already stands under
    `discussion_publishing`; False for a plan with no session to name.

    The refusal comes first because its remedy is a reset and a fresh round: a
    marker written for such a commit would only bring later ticks back to it.
    """
    if not _plan_pr._attributable_plan(run, artifact):
        return False
    marked = run.state.get(_state._PUBLISHING_SHA) == artifact.head_sha
    if marked and run.state.get(
        _pinned_keys.PARK_REASON,
    ) == _state._DISCUSSION_PUBLISHING:
        return True
    run.state.set(_state._PUBLISHING_SHA, artifact.head_sha)
    run.state.set(_pinned_keys.PARK_REASON, _state._DISCUSSION_PUBLISHING)
    run.gh.write_pinned_state(run.issue, run.state)
    return True


def _hold_unreadable_plan_pr(
    run: _models._DiscussionRun, artifact: _models._PlanArtifact,
) -> None:
    """Stop a publication that cannot be told from one already finished.

    Nothing is pushed or opened. A later tick asks again from the marker, where
    `_marked_publication` leaves one.
    """
    log.warning(
        "issue=#%s holding the publication of %s: GitHub could not say "
        "whether %s is already on a pull request for %s",
        run.issue.number, artifact.plan_path, artifact.head_sha,
        artifact.branch,
    )
    _marked_publication(run, artifact)


def _permitted_lease(
    run: _models._DiscussionRun, artifact: _models._PlanArtifact,
) -> str | None:
    """What this push may overwrite on the remote, or None having said why not.

    "" where the remote has no such branch; any other tip has to be one the
    commit being published contains.
    """
    remote_tip = _branch_transport._remote_branch_tip(
        run.spec, artifact.worktree, artifact.branch,
    )
    if remote_tip is None:
        _publication_parks._park_diverged_plan_branch(run, artifact, remote_tip)
        return None
    if not remote_tip:
        return remote_tip
    if _artifact._readable_remote_tip(
        run, artifact, remote_tip,
    ) and _verification_probes._commit_contains(
        artifact.worktree, remote_tip, artifact.head_sha,
    ):
        return remote_tip
    _publication_parks._park_diverged_plan_branch(run, artifact, remote_tip)
    return None
