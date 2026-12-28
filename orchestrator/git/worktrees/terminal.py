# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Cleanup for an issue that will not be worked in its worktree again.

Both entry points compose the same local teardown from ``cleanup`` and
differ only in what the stage left behind: the question stage never
pushed, so it has no remote side to reap, while a terminal PR does.
Keeping them together keeps that single divergence visible instead of
duplicating the local ordering in two stages.

Both delete a branch only when it is the issue's exact current-layout
name, tested against the branch the record names (`_recorded_branch`)
rather than the live resolver's reading of it. A pinned or resolved branch
that is anything else -- the flat
`orchestrator/issue-<n>`, another repository's branch, any other name in
the namespace -- is left on both hosts for manual disposition, since an
`orchestrator/` prefix, a flat name, or an authentic pin alone is no proof
that this issue owns it. The checkout comes down only where ``cleanup``
proves it the issue's own, and neither happens at all where another
configured repository derives the same branch name or checkout directory
(`_attributable`).
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import attribution, cleanup, naming as _naming
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys

# The channel is named for the worktree-lifecycle domain rather than for
# this module's path: operators filter the rendered
# `orchestrator.worktree_lifecycle` prefix and attach handlers to it, so
# every owner in this package reports where their filters already point.
log = logging.getLogger("orchestrator.worktree_lifecycle")

# What every line the question teardown logs is prefixed with.
_QUESTION_PREFIX = "question "


def _recorded_branch(
    state: PinnedState, spec: _config_models.RepoSpec, issue_number: int,
) -> str:
    """The branch a teardown of this issue is pointed at, as the record names it.

    The pinned value itself whenever the record carries one, rather than what
    the live resolver makes of it: the resolver refuses every pin but the
    current-layout name, and a teardown has to say which branch it is leaving
    for a human. A pin that is no string is spelled out so it is refused
    rather than read as nothing pinned. With nothing pinned, a record that
    names no pull request is fresh work, and its branch is the current-layout
    derivation; one that records a pull request names no branch at all, which
    is spelled as the empty name so `_owned_branch` refuses it and no derived
    name is deleted in its place.
    """
    pinned = state.get(_pinned_keys.BRANCH)
    if pinned is None:
        return _naming._admitted_branch(state, spec, issue_number) or ""
    return pinned if isinstance(pinned, str) else repr(pinned)


def _owned_branch(
    spec: _config_models.RepoSpec,
    issue_number: int,
    branch: str | None,
    log_prefix: str,
) -> str | None:
    """The branch a teardown of this issue may delete, or None.

    The current derivation when nothing else was named or the name handed in
    is exactly it. Anything else is refused here, before either host is
    touched, and said once on the lifecycle channel so an operator knows which
    branch is waiting for them.
    """
    current = _naming._branch_name(spec, issue_number)
    if branch is None or branch == current:
        return current
    log.warning(
        "issue=#%d %sbranch %r is not this issue's current branch %r; "
        "leaving it for manual disposition",
        issue_number, log_prefix, branch, current,
    )
    return None


def _attributable(
    spec: _config_models.RepoSpec, issue_number: int, log_prefix: str,
) -> bool:
    """Whether this issue's checkout and branch are this repository's alone.

    Asked of every configured repository at once, as the scan asks it: a name
    another entry derives identically could be that entry's issue of the same
    number, so neither the tree nor the ref is touched.
    """
    if attribution._sole_claimant(
        spec, issue_number, config.default_repo_specs(),
    ):
        return True
    log.warning(
        "issue=#%d %scheckout and branch could belong to another configured "
        "repository; leaving both for manual disposition",
        issue_number, log_prefix,
    )
    return False


def _cleanup_question_worktree(
    spec: _config_models.RepoSpec, issue_number: int, *, branch: str | None = None,
) -> None:
    """Tear down the per-issue worktree and local branch after a
    `_handle_question` tick.

    The question stage spawns the agent in the same `issue-N`
    worktree the implementing stage uses, but the agent is read-only
    -- it never commits or pushes. Leaving the worktree on disk
    between ticks lets the per-tick `_refresh_base_and_worktrees`
    treat it as a pre-PR worktree behind base and merge
    `origin/<base>` into it, accreting local commits on a read-only
    question branch. A later relabel to `implementing` then either
    trips the `question_unsafe_relabel` guard (worktree still on
    disk) or, if a stale local branch survives a worktree GC, falls
    through to the recovered-worktree push path. Either way the
    "question responses without PRs / read-only" contract breaks.

    Called from every safe-exit of `_handle_question` (answer,
    silent, no-resume return). Skipped for the parks that
    explicitly KEEP the worktree so the operator can inspect what
    the misbehaving agent did (`question_commits`, `question_dirty`,
    `question_timeout`); the workflow-label skip in
    `_sync_worktree_with_base` then prevents base sync from
    mutating those kept worktrees behind the operator's back.

    Removes the worktree AND the local branch. The next answer /
    resume / relabel rebuilds the worktree from a fresh
    `origin/<base>`; agent session state lives in pinned state, not
    in the worktree, so resume across the cleanup works. A `branch`
    that is not the issue's current-layout name is kept
    (`_owned_branch`), and the checkout at the current path comes down
    only where it is proven the issue's own.

    No remote-side step -- the question stage never pushed, so
    there is no remote branch to delete. Best-effort: each step
    swallows its own error so cleanup never raises out of the
    handler. Serialized via `_target_root_lock` for the same
    `.git/config.lock` reason described on `_ensure_worktree`.
    """
    if not _attributable(spec, issue_number, _QUESTION_PREFIX):
        return
    owned = _owned_branch(spec, issue_number, branch, _QUESTION_PREFIX)
    cleanup._remove_issue_worktree(spec, issue_number, log_prefix=_QUESTION_PREFIX)
    if owned is not None:
        cleanup._delete_local_issue_branch(
            spec, issue_number, owned, log_prefix=_QUESTION_PREFIX,
        )


def _cleanup_terminal_branch(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    *,
    branch: str | None = None,
) -> None:
    """Remove the per-issue worktree and delete the local + remote branches.

    Called after the PR for `issue_number` reached a terminal state -- either
    merged externally by a human (the orchestrator is permanently manual-
    merge-only and its client has no merge call) or closed without merge.
    Best-effort: each step swallows its own error so a leftover
    worktree or branch never raises out of the terminal handler -- by the
    time we reach here the issue has already flipped to `done` or
    `rejected`, and a stale ref is tidiness, not correctness.

    `branch` is the one the caller resolved off the pinned record, and
    it is deleted only when it is exactly `_branch_name(spec,
    issue_number)` (`_owned_branch`). Any other name -- a flat
    `orchestrator/issue-<n>`, another repository's branch, any other
    name in the `orchestrator/` namespace -- is kept on both hosts and
    no derived name is deleted in its place, and the branches wait for a
    human. The checkout at this issue's current path comes down only
    where it is proven the issue's own, so a tree standing on such a
    branch stays with it.

    Order matters: the worktree must come down before `git branch -D`,
    because git refuses to delete a branch that's still checked out in a
    worktree. Remote delete is last so a local-side failure does not block
    cleaning up the GitHub side (which is what the operator actually sees
    in the repo's branch list). All local `_git` calls run from
    `spec.target_root` so the multi-repo loop tidies the right clone.

    Both local-side steps are serialized by the per-target_root lock
    because `worktree remove` and `branch -D` write to the parent
    `.git/config` and `.git/refs`; without the lock a concurrent
    `_ensure_worktree` on another worker thread races on
    `.git/config.lock`. The remote delete is a GitHub-side HTTP call
    (no local git plumbing) and stays outside the lock.
    """
    if not _attributable(spec, issue_number, ""):
        return
    owned = _owned_branch(spec, issue_number, branch, "")

    # Each helper contains its own exception boundary so a local failure
    # cannot skip the next cleanup surface.
    cleanup._remove_issue_worktree(spec, issue_number)
    if owned is None:
        return
    cleanup._delete_local_issue_branch(spec, issue_number, owned)

    try:
        gh.delete_remote_branch(owned)
    except Exception:
        log.exception(
            "issue=#%d remote branch %r delete raised", issue_number, owned,
        )
