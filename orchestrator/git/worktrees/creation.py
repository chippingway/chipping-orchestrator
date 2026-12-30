# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Create issue and PR worktrees while preserving their unpushed commits.

Both creators refuse a branch other than the issue's current-layout one, and a
standing checkout not proven the issue's own, before a checkout is removed,
added, or reused (`naming.BranchRefused`). What the proof asks, and which roads
ask it of a checkout already standing there, are in
`docs/state-machine.md#per-tick-flow-workflowengineticktick` ("Branch refusal").

Git is handed the short names `<branch>`, `<remote>/<branch>`, and
`<remote>/<base>`. What is said here of the refs they stand for assumes no other
ref shares the name, and a checkout just added is not proven here.
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import branch_transport, commands, commit_counts, locks
from orchestrator.git.worktrees import anchoring as _anchoring, evidence, naming as _naming, paths
from orchestrator.git.worktrees.models import ProbeAnswer

log = logging.getLogger("orchestrator.worktree_lifecycle")

_WORKTREE_ADD = ("worktree", "add")

_WORKTREE_REMOVE_FORCE = ("worktree", "remove", "--force")


def _proven_checkout(
    spec: _config_models.RepoSpec, issue_number: int, worktree: Path, *, rebasing: bool = False,
) -> Path:
    """`worktree` once it is proven this issue's own checkout, or `BranchRefused`.

    Reads only: the proof, and what `rebasing` admits, are
    `evidence._checkout_identity`'s. A foreign tree is refused however many
    commits it holds past base, and so is one whose identity nothing could
    read.
    """
    identity = evidence._checkout_identity(spec, issue_number, worktree, rebasing=rebasing)
    if identity is ProbeAnswer.CONFIRMED:
        return worktree
    log.warning(
        "issue=#%d checkout %s is not proven this issue's own on %r (%s); "
        "refusing to work, reuse, or remove it and leaving it for manual "
        "disposition", issue_number, worktree,
        _naming._branch_name(spec, issue_number), identity,
    )
    raise _naming.BranchRefused(f"issue #{issue_number} has a checkout that is not its own")


def _retained_checkout(
    spec: _config_models.RepoSpec, issue_number: int, *, rebasing: bool = False,
) -> Path | None:
    """The checkout standing at this issue's path once proven its own, or None where none is found there.

    A path that does not read as existing is None only where it resolves to the
    issue's layout location (`evidence._at_layout_path`): one a symlinked
    per-repository directory or a dangling link would send somewhere else --
    the flat layout among them -- raises `BranchRefused`.
    """
    worktree = paths._worktree_path(spec, issue_number)
    if worktree.exists():
        return _proven_checkout(spec, issue_number, worktree, rebasing=rebasing)
    placed = evidence._at_layout_path(spec, issue_number, worktree)
    if placed is ProbeAnswer.CONFIRMED:
        return None
    log.warning(
        "issue=#%d checkout path %s does not resolve to its layout location "
        "(%s); refusing to create a checkout there", issue_number, worktree, placed,
    )
    raise _naming.BranchRefused(f"issue #{issue_number} has a checkout path outside its layout")


def _reused_checkout(
    spec: _config_models.RepoSpec, issue_number: int, branch: str,
) -> Path | None:
    """The checkout at this issue's path when a creator keeps it, else None.

    A branch other than the issue's current-layout name is refused, and so is a
    tree `_retained_checkout` cannot prove the issue's own.

    Over its own checkout the commits past base decide, pushed or not: a tree
    carrying some is kept as it stands, uncommitted edits included, and one with
    none, or with a count that did not return, goes to a forced removal whose
    result is not read. The local branch outlives the removal, so what was
    committed is not lost with it.
    """
    current = _naming._branch_name(spec, issue_number)
    if branch != current:
        log.warning(
            "issue=#%d was asked for a checkout on %r, which is not its "
            "current branch %r; refusing it", issue_number, branch, current,
        )
        raise _naming.BranchRefused(f"issue #{issue_number} has no checkout on {branch!r}")
    wt = _retained_checkout(spec, issue_number)
    if wt is None:
        return None
    if _has_new_commits(spec, wt):
        log.info(
            "issue=#%d worktree has unpushed commits; reusing", issue_number,
        )
        return wt
    commands._git(*_WORKTREE_REMOVE_FORCE, str(wt), cwd=spec.target_root)
    return None


def _ensure_worktree(
    spec: _config_models.RepoSpec, issue_number: int, *, branch: str,
) -> Path:
    """Return a worktree for the issue's branch, reusing its own with commits past base.

    Without one to reuse, git is asked for a worktree on `branch` where that name
    resolves in the clone, and for a new branch at `<remote>/<base>` where it does
    not. One git refuses raises `RuntimeError`.

    Adding a worktree can write the parent clone's `.git/config`, so the
    per-target_root lock keeps two tick fan-out threads from colliding on
    `.git/config.lock`.
    """
    with locks._target_root_lock(spec.target_root):
        paths._repo_worktrees_root(spec).mkdir(parents=True, exist_ok=True)
        reused = _reused_checkout(spec, issue_number, branch)
        if reused is not None:
            return reused
        wt = paths._worktree_path(spec, issue_number)

        branch_transport._authed_target_fetch(spec, spec.base_branch)

        have_branch = commands._git(
            *_anchoring._VERIFY_REF, branch, cwd=spec.target_root,
        ).returncode == 0
        if have_branch:
            worktree_result = commands._git(
                *_WORKTREE_ADD, str(wt), branch, cwd=spec.target_root,
            )
        else:
            worktree_result = commands._git(
                *_WORKTREE_ADD, "-b", branch, str(wt),
                f"{spec.remote_name}/{spec.base_branch}",
                cwd=spec.target_root,
            )
        if worktree_result.returncode != 0:
            raise RuntimeError(
                f"git worktree add failed: {worktree_result.stderr}"
            )
        return wt


def _ensure_pr_worktree(
    spec: _config_models.RepoSpec, issue_number: int, *, branch: str,
) -> Path:
    """Like `_ensure_worktree`, but where `branch` does not resolve in the clone,
    the new branch is asked for at `_pr_branch_start_point` instead of at
    `<remote>/<base>`.

    The `commands._git` calls carry no token, so they skip the transport
    hardening: the fetch that does goes through `branch_transport`, which
    hardens itself.
    """
    with locks._target_root_lock(spec.target_root):
        paths._repo_worktrees_root(spec).mkdir(parents=True, exist_ok=True)
        reused = _reused_checkout(spec, issue_number, branch)
        if reused is not None:
            return reused
        wt = paths._worktree_path(spec, issue_number)

        # The base fetch decides nothing on its own; whether the branch's
        # landed is what the start point below is told.
        _anchoring._fetch_for_restore(spec, issue_number, spec.base_branch)
        fetched = _anchoring._fetch_for_restore(spec, issue_number, branch)

        have_local = commands._git(
            *_anchoring._VERIFY_REF, branch, cwd=spec.target_root,
        ).returncode == 0
        if have_local:
            worktree_result = commands._git(
                *_WORKTREE_ADD, str(wt), branch, cwd=spec.target_root,
            )
        else:
            worktree_result = commands._git(
                *_WORKTREE_ADD, "-b", branch, str(wt),
                _pr_branch_start_point(spec, issue_number, branch, fetched),
                cwd=spec.target_root,
            )
        if worktree_result.returncode != 0:
            raise RuntimeError(
                f"git worktree add failed: {worktree_result.stderr}"
            )
        return wt


def _pr_branch_start_point(
    spec: _config_models.RepoSpec, issue_number: int, branch: str, fetched: bool,
) -> str:
    """The name a PR branch with no local ref left is to be rebuilt from.

    `<remote>/<branch>` where `fetched` says this tick's fetch succeeded and its
    tracking ref resolves by its full name, and `<remote>/<base>` only where the remote
    ITSELF says there is no such branch. The base's own fetch is not asked about, so
    that name can be the base as this clone last saw it. Neither is checked as the
    short name git is then given. Why a `<remote>/<branch>` a failed fetch left behind
    is not used, and why a deleted branch must not fail every later tick, are in
    `docs/state-machine.md#_handle_resolving_conflict-label-workflowresolving_conflict`
    ("_handle_resolving_conflict"). The remote's answer is about the
    branch alone: it does not say what became of the commits the branch carried.

    A missing remote-tracking ref is NOT that answer on its own. A fetch that
    could not run leaves exactly the same gap -- an expired token, a remote that
    was unreachable, a host that has never fetched this branch -- and reading it
    as a deletion would rebuild a live PR at base, on a tree its commits are
    missing from, and risk losing them to a later force-push. So the remote
    is asked, and only "no such ref" is absence: an unanswerable read or a
    branch that is plainly still there raises instead, for the next tick to
    retry.
    """
    pr_ref = f"{spec.remote_name}/{branch}"
    have_remote = fetched and commands._git(
        *_anchoring._VERIFY_REF, f"refs/remotes/{pr_ref}", cwd=spec.target_root,
    ).returncode == 0
    if have_remote:
        return pr_ref
    remote_tip = branch_transport._remote_branch_tip(
        spec, spec.target_root, branch,
    )
    if remote_tip is None:
        raise RuntimeError(
            f"cannot restore {branch}: no local ref, no fresh {pr_ref}, and "
            "the remote could not be asked whether that branch still exists",
        )
    if remote_tip:
        raise RuntimeError(
            f"cannot restore {branch}: no local ref and no fresh {pr_ref}, "
            f"but the remote still has that branch at {remote_tip}",
        )
    log.warning(
        "issue=#%d has no local %s and the remote has no such branch; "
        "rebuilding the checkout from %s/%s -- a merged PR's branch is "
        "deleted and what it carried is in the base", issue_number, branch,
        spec.remote_name, spec.base_branch,
    )
    return f"{spec.remote_name}/{spec.base_branch}"


def _has_new_commits(
    spec: _config_models.RepoSpec, worktree: Path, unread: bool | None = False,
) -> bool | None:
    """Whether `worktree`'s HEAD carries a commit ahead of `<remote>/<base>`; `unread` where the count did not return.

    The default reads a walk that failed as no commit ahead, and None tells the
    two apart.

    Malformed output raises (`commit_counts._commit_count`), so no checkout is
    force-removed on it as one with nothing to publish.
    """
    ahead = commit_counts._commit_count(
        worktree, f"{spec.remote_name}/{spec.base_branch}..HEAD", raises_malformed=True,
    )
    return unread if ahead is None else ahead > 0
