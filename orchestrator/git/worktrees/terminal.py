# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Teardown of an issue's checkout and branch once a stage is done with them.

Both entry points compose the same local teardown from ``cleanup`` and
differ only in what the stage left behind: the question stage never
pushed, so it has no remote side to reap, while a terminal PR does.

Which branch and checkout a teardown may take is in
`docs/state-machine.md#per-tick-flow-workflowengineticktick` ("Branch refusal").
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import attribution, cleanup, naming as _naming
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys

log = logging.getLogger("orchestrator.worktree_lifecycle")

_QUESTION_PREFIX = "question "


def _recorded_branch(
    state: PinnedState, spec: _config_models.RepoSpec, issue_number: int,
) -> str:
    """The branch a teardown of this issue is pointed at, as the record names it.

    The pinned value itself whenever the record carries one, rather than what
    the live resolver makes of it: the resolver refuses every pin but the
    current-layout name, and a teardown has to say which branch it is leaving
    for a human. A pin that is no string is spelled out so it is refused
    rather than read as nothing pinned. With nothing pinned
    `naming._admitted_branch` answers, and where it names none the answer is the
    empty name, so `_owned_branch` refuses it and no derived name is deleted in
    its place.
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

    Asked of every configured repository, whichever clone it works in: a name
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

    Nothing is touched where another configured repository derives the same
    branch or checkout directory (`_attributable`). A `branch` that is not the
    issue's current-layout name is kept (`_owned_branch`), and the checkout
    comes down only where it is proven the issue's own.

    Best-effort: each removal swallows its own error.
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

    The checkout and the local branch are taken on the terms of
    `_cleanup_question_worktree`, and the remote branch on the local one's. No
    derived name is deleted in place of a `branch` that is kept.
    """
    if not _attributable(spec, issue_number, ""):
        return
    owned = _owned_branch(spec, issue_number, branch, "")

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
