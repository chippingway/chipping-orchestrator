# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Asking whether a commit is already on a pull request, and in what state.

A pull-request lookup GitHub could not answer is handed back as
`PR_LOOKUP_UNREADABLE`, not as "no pull request". What each state means to a
publication, and when a caller may act on it, is in
`docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").
"""
from __future__ import annotations

from orchestrator.git import branch_transport as _branch_transport
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.github import pull_request_reads as _pr_reads
from orchestrator.workflow.stages.discussion import (
    artifact as _artifact,
    models as _models,
)

_OPEN_PR_STATE = "open"

_CLOSED_PR_STATE = "closed"

# Every verdict the humans can leave on a pull request, since to a publication a
# merge and a close are the same "nothing left to push here".
_DECIDED_PR_STATES = frozenset((_CLOSED_PR_STATE, "merged"))


def _settled_plan_pr(
    run: _models._DiscussionRun, artifact: _models._PlanArtifact, commit: str,
):
    """The pull request that leaves this commit nothing to publish, if any.

    Asked in the order the two lookups cost: the merged and closed readings are
    one lookup between them, while the open reading has to establish the remote
    tip and its ancestry first. `PR_LOOKUP_UNREADABLE` from either is the answer:
    it is truthy, so the first lookup's keeps the second from being made.
    """
    return _plan_pr_by_commit(
        run, artifact, commit, _DECIDED_PR_STATES,
    ) or _plan_pr_overtaken(run, artifact, commit)


def _plan_pr_by_commit(
    run: _models._DiscussionRun,
    artifact: _models._PlanArtifact,
    commit: str,
    wanted_states: frozenset,
):
    """The pull request found carrying this commit, when it is in one of these states."""
    plan_pr = run.gh.find_pr_for_commit(
        branch=artifact.branch,
        base=run.spec.base_branch,
        head_sha=commit,
    )
    if plan_pr is _pr_reads.PR_LOOKUP_UNREADABLE:
        return plan_pr
    if plan_pr is None or run.gh.pr_state(plan_pr) not in wanted_states:
        return None
    return plan_pr


def _plan_pr_overtaken(
    run: _models._DiscussionRun, artifact: _models._PlanArtifact, commit: str,
):
    """An open pull request carrying this commit with newer work on top of it.

    A remote tip nothing could read here answers None, and is left to the
    caller's own reading of the branch. `commit` need not be the tip `artifact`
    was read at.
    """
    remote_tip = _branch_transport._remote_branch_tip(
        run.spec, artifact.worktree, artifact.branch,
    )
    moved_past = (
        remote_tip
        and remote_tip != commit
        and _artifact._readable_remote_tip(run, artifact, remote_tip)
        and _verification_probes._commit_contains(
            artifact.worktree, commit, remote_tip,
        )
    )
    if not moved_past:
        return None
    plan_pr = run.gh.find_pr_for_commit(
        branch=artifact.branch,
        base=run.spec.base_branch,
        head_sha=commit,
    )
    if plan_pr is _pr_reads.PR_LOOKUP_UNREADABLE:
        return plan_pr
    if plan_pr is None or run.gh.pr_state(plan_pr) != _OPEN_PR_STATE:
        return None
    return plan_pr
