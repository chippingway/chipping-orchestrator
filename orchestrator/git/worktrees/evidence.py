# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Tri-state checkout identity and cleanliness evidence.

A reclaim must prove that this is the issue's own checkout before interpreting
what it carries. Dirty, ignored, foreign, and unreadable trees remain distinct
answers so deletion never mistakes an unasked question for an empty tree. What
a live road does with the identity is in
`docs/state-machine.md#per-tick-flow-workflowengineticktick` ("Branch refusal")."""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.verification import status as _worktree_status
from orchestrator.git.worktrees import (
    evidence_reads as _evidence_reads,
    naming as _naming,
    paths,
    probes,
    tip_evidence as _tip_evidence,
)
from orchestrator.git.worktrees.models import ProbeAnswer

log = logging.getLogger("orchestrator.worktree_lifecycle")


def _clean_worktree(worktree: Path) -> ProbeAnswer:
    """Whether this checkout PROVED it is carrying nothing loose.

    A tree the probe under this will not vouch for -- a status it could not
    take, or an index carrying a suppressed entry -- is `UNREADABLE`, never
    `REFUTED`, whatever paths that reading named.

    A checkout the read cannot reach is answered the same way rather than
    raised over, and the boundary is total because the ways it fails are not
    all of one kind. The scan named the directory some moments earlier and an
    agent owns what is under it, so by now the path can be gone -- which fails
    the spawn with an `OSError` -- or be a symlink loop, which fails in the
    `Path.resolve` behind the `--work-tree` argument and fails as a
    `RuntimeError` on Python 3.12 while merely coming back unchanged on 3.13.
    A probe whose contract is three answers may not have a fourth
    (`maintenance._maintained_candidates`).
    """
    try:
        status = _worktree_status._worktree_status(worktree)
    except Exception:
        log.warning(
            "the checkout %s could not be reached", worktree, exc_info=True,
        )
        return ProbeAnswer.UNREADABLE
    if not status.readable:
        log.debug("the checkout %s would not report its status", worktree)
        return ProbeAnswer.UNREADABLE
    if status.paths:
        return ProbeAnswer.REFUTED
    return ProbeAnswer.CONFIRMED


def _nothing_ignored(worktree: Path) -> ProbeAnswer:
    """Whether this checkout PROVED it is hiding nothing under its own rules.

    `_clean_worktree` does not answer for this, since git counts an untracked
    path the ignore rules cover as no change. `REFUTED` names in the log what
    `status._ignored_paths` listed.

    Total and tri-state like the read beside it, and for the same reasons.
    """
    try:
        hidden = _worktree_status._ignored_paths(worktree)
    except Exception:
        log.warning(
            "the checkout %s could not be reached", worktree, exc_info=True,
        )
        return ProbeAnswer.UNREADABLE
    if hidden is None:
        log.debug("the checkout %s would not report what it hides", worktree)
        return ProbeAnswer.UNREADABLE
    if hidden:
        log.info(
            "the checkout %s is hiding %s under its own ignore rules",
            worktree, ", ".join(hidden),
        )
        return ProbeAnswer.REFUTED
    return ProbeAnswer.CONFIRMED


def _shared_repository(spec: _config_models.RepoSpec, worktree: Path) -> ProbeAnswer:
    """Whether this checkout is a worktree of the configured clone.

    A directory sitting at the path this issue's checkout belongs at need not be
    the checkout: an agent can run `git init` in it, an operator can park an
    unrelated clone there. What answers is whether its store is the configured
    clone's, and that is only half of it, so the path has to be the root of its
    own work tree too (`evidence_reads._rooted_here`).
    """
    checkout_dir = probes._checkout_clone(worktree)
    clone_dir = probes._checkout_clone(spec.target_root)
    if checkout_dir is None or clone_dir is None:
        return ProbeAnswer.UNREADABLE
    if checkout_dir != clone_dir:
        return ProbeAnswer.REFUTED
    return _evidence_reads._rooted_here(worktree)


def _head_ref(worktree: Path) -> tuple[ProbeAnswer, str]:
    """Whether this checkout's HEAD is on a branch, and which one.

    A detached HEAD is `REFUTED` rather than unreadable: `symbolic-ref
    --quiet` spells it as the plain no it is. The name comes back stripped of
    `refs/heads/`, as `naming._branch_name` spells a branch.
    """
    head = _evidence_reads._hardened_read(worktree, "symbolic-ref", "--quiet", _tip_evidence._HEAD)
    if head is None:
        return ProbeAnswer.UNREADABLE, ""
    if head.returncode == _tip_evidence._GIT_NEGATIVE:
        return ProbeAnswer.REFUTED, ""
    named = (head.stdout or "").strip()
    if head.returncode != 0 or not named.startswith(_tip_evidence._LOCAL_REF_PREFIX):
        log.debug(
            "could not read the HEAD of %s: %s",
            worktree, (head.stderr or "").strip(),
        )
        return ProbeAnswer.UNREADABLE, ""
    return ProbeAnswer.CONFIRMED, named[len(_tip_evidence._LOCAL_REF_PREFIX):]


def _head_is_own_branch(
    spec: _config_models.RepoSpec, issue_number: int, worktree: Path, rebasing: bool,
) -> ProbeAnswer:
    """Whether this checkout's HEAD is on the branch this issue publishes under.

    Only the current layout's exact name is accepted.

    `rebasing` lets a detached HEAD answer for the branch an unfinished rebase
    in the tree is rewriting (`evidence_reads._rebased_branch`), held to the
    same exact name.
    """
    answer, branch = _head_ref(worktree)
    if answer is ProbeAnswer.REFUTED and rebasing:
        answer, branch = _evidence_reads._rebased_branch(worktree)
    if answer is not ProbeAnswer.CONFIRMED:
        return answer
    if branch != _naming._branch_name(spec, issue_number):
        return ProbeAnswer.REFUTED
    return ProbeAnswer.CONFIRMED


def _at_layout_path(
    spec: _config_models.RepoSpec, issue_number: int, worktree: Path,
) -> ProbeAnswer:
    """Whether this checkout is reached at the issue's own layout path.

    Every read and every removal of the tree acts on whatever the path
    resolves to, so a symlink at the issue's path -- or a per-repository
    parent that is one -- would hand them another tree entirely, a flat
    checkout an earlier layout left included. The path has to resolve to
    exactly where the layout puts this issue's checkout under `WORKTREES_DIR`,
    which may itself be configured through a symlink. A resolution that raises,
    as a symlink loop's does on Python 3.12, is unread rather than refuted;
    from 3.13 on a loop resolves to itself. A path the layout does not derive
    under `WORKTREES_DIR` at all is refuted. A path with nothing at it resolves
    through whatever of it exists, so the same answer says where a checkout
    created there would land.
    """
    try:
        layout = paths._worktree_path(spec, issue_number).relative_to(config.WORKTREES_DIR)
    except ValueError:
        return ProbeAnswer.REFUTED
    try:
        placed = worktree.resolve() == config.WORKTREES_DIR.resolve() / layout
    except (OSError, RuntimeError):
        return ProbeAnswer.UNREADABLE
    return ProbeAnswer.CONFIRMED if placed else ProbeAnswer.REFUTED


def _checkout_identity(
    spec: _config_models.RepoSpec, issue_number: int, worktree: Path, *, rebasing: bool = False,
) -> ProbeAnswer:
    """Whether this checkout is this issue's own, by its path, its repository, and its branch.

    Three things have to hold and none implies another: the path has to be
    the issue's own rather than a symlink to some other tree, a worktree of
    the configured clone can be sitting on any branch in it, and a HEAD naming
    this issue's branch can belong to a repository somebody else made. The
    placement is asked first and the repository next, because a HEAD read
    against a tree that is not ours answers about a ref store this
    classification is not entitled to reason about. `rebasing` also admits a
    detached HEAD whose unfinished rebase is rewriting this issue's branch.
    """
    placed = _at_layout_path(spec, issue_number, worktree)
    if placed is not ProbeAnswer.CONFIRMED:
        return placed
    shared = _shared_repository(spec, worktree)
    if shared is not ProbeAnswer.CONFIRMED:
        return shared
    return _head_is_own_branch(spec, issue_number, worktree, rebasing)
