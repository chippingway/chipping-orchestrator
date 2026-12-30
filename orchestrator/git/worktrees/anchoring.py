# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Refresh and anchor a checkout whose contribution the caller has already proved.

The target-root lock covers refresh, target validation, and branch movement.
A live PR must still name the caller's expected head on the remote; only a caller
that establishes the PR is over may ask for a freshly fetched base. A standing
checkout is proven the issue's own again before it is reset
(`_move_branch_onto`). The plan handoff this serves is in
`docs/state-machine.md#_handle_discussion-label-discussion`.
"""
from __future__ import annotations

import logging

from orchestrator.config import models as _config_models
from orchestrator.git import branch_transport, commands, locks
from orchestrator.git.worktrees import evidence, naming as _naming, paths
from orchestrator.git.worktrees.models import ProbeAnswer

log = logging.getLogger("orchestrator.worktree_lifecycle")

# Creation and anchoring must agree on whether a restoration ref exists.
_VERIFY_REF = ("rev-parse", "--verify", "--quiet")


def _fetch_for_restore(
    spec: _config_models.RepoSpec, issue_number: int, branch: str,
) -> bool:
    """Fetch one ref a checkout may be restored from, saying so when it fails.

    False where the fetch failed, which is logged because a silent failure is
    what turns a network blip into a checkout rebuilt from the wrong place.
    """
    fetch_result = branch_transport._authed_target_fetch(spec, branch)
    if fetch_result.returncode != 0:
        log.warning(
            "issue=#%d fetch of %s failed while restoring the checkout: %s",
            issue_number, branch, (fetch_result.stderr or "").strip(),
        )
    return fetch_result.returncode == 0


def _anchor_pr_worktree(
    spec: _config_models.RepoSpec, issue_number: int, *, branch: str, head_sha: str,
) -> str | None:
    """Bring the per-issue branch, and its checkout, onto a PR's own head.

    Only for a caller that has already established the checkout is clean and
    sitting exactly where it certified: the reset discards changes to tracked
    files and any commit the target does not carry.

    Returns the SHA the branch now sits at: `head_sha`, or the base tip where
    `head_sha` is empty, which is how a caller says the pull request is over.
    None means no commit was established to move onto, or the move failed.
    """
    with locks._target_root_lock(spec.target_root):
        _fetch_for_restore(spec, issue_number, branch)
        target = _anchor_target(spec, issue_number, branch, head_sha)
        if target is None:
            return None
        if not _move_branch_onto(spec, issue_number, branch, target):
            return None
        return target


def _anchor_target(
    spec: _config_models.RepoSpec, issue_number: int, branch: str, head_sha: str,
) -> str | None:
    """The commit the branch has to end up on, or None when nothing says which.

    A named head is checked against the remote even where it resolves locally:
    a human can push over it once the caller has read it, and the fetch can
    leave it resolving as an ancestor of their commit. A branch the remote has
    moved, no longer has, or could not be asked about, and a head this host
    does not hold, are None rather than the base.
    """
    if not head_sha:
        return _base_anchor(spec, issue_number, branch)
    remote_tip = branch_transport._remote_branch_tip(
        spec, spec.target_root, branch,
    )
    if remote_tip != head_sha:
        log.warning(
            "issue=#%d cannot anchor %s on %s: the remote %s",
            issue_number, branch, head_sha,
            _unanchorable_branch_reading(remote_tip),
        )
        return None
    if not _resolved_commit(spec, f"{head_sha}^{{commit}}"):
        log.warning(
            "issue=#%d cannot anchor %s on %s: the remote is still on that "
            "commit but this host could not fetch it",
            issue_number, branch, head_sha,
        )
        return None
    return head_sha


def _unanchorable_branch_reading(remote_tip: str | None) -> str:
    """Say whether the branch moved, is gone, or could not be asked about: the remedy differs."""
    if remote_tip is None:
        return "could not be asked about the branch"
    if not remote_tip:
        return (
            "no longer has that branch at all, so what it carried is not in "
            "the base and there is nothing to anchor on"
        )
    return f"has moved that branch on to {remote_tip}"


def _base_anchor(
    spec: _config_models.RepoSpec, issue_number: int, branch: str,
) -> str | None:
    """The base tip, freshly fetched, as the commit a finished PR ends on.

    None where the refresh failed: the remote-tracking ref an earlier fetch
    left still resolves and can name the base from before the merge.
    """
    if not _fetch_for_restore(spec, issue_number, spec.base_branch):
        log.warning(
            "issue=#%d cannot anchor %s on the base: its refresh failed, so "
            "%s/%s names the base only as this clone last saw it",
            issue_number, branch, spec.remote_name, spec.base_branch,
        )
        return None
    base_ref = f"refs/remotes/{spec.remote_name}/{spec.base_branch}"
    log.info(
        "issue=#%d anchoring %s on %s: its pull request is over, so what it "
        "carried is in the base", issue_number, branch, base_ref,
    )
    return _resolved_commit(spec, base_ref) or None


def _resolved_commit(spec: _config_models.RepoSpec, revision: str) -> str:
    """The SHA a revision names in the parent clone, or '' where git resolves none."""
    resolved = commands._git_hardened(
        *_VERIFY_REF, revision, cwd=spec.target_root,
    )
    if resolved.returncode != 0:
        return ""
    return (resolved.stdout or "").strip()


def _move_branch_onto(
    spec: _config_models.RepoSpec, issue_number: int, branch: str, head_sha: str,
) -> bool:
    """Move the branch to `head_sha`, taking its checkout with it.

    A checkout on disk is reset rather than the ref rewritten under it: moving
    the ref alone would leave the tree it belongs to a commit behind, so the
    difference would read as uncommitted local edits and the next probe would
    call the tree dirty. The branch is moved as a ref where the issue's own path
    does not read as existing, which is no proof that nothing is there.

    Both go through the hardened envelope, and the reset also names the tree it
    is aimed at, which the envelope cannot answer for
    (`docs/architecture.md#hardened-local-git-gitcommands_git_hardened`).

    The checkout is proven the issue's own first, because the reset moves
    whatever branch the tree is on and discards its changes to tracked files,
    and the caller's proof was taken before the fetch: a tree switched onto the
    flat branch while the fetch ran raises `naming.BranchRefused` with its head,
    index, and files untouched.
    """
    worktree = paths._worktree_path(spec, issue_number)
    if worktree.exists():
        identity = evidence._checkout_identity(spec, issue_number, worktree)
        if identity is not ProbeAnswer.CONFIRMED:
            log.warning(
                "issue=#%d checkout %s is not proven this issue's own (%s); "
                "refusing to move it onto %s and leaving it for manual "
                "disposition", issue_number, worktree, identity, head_sha,
            )
            raise _naming.BranchRefused(f"issue #{issue_number} has a checkout that is not its own")
        moved = commands._git_hardened(
            commands._work_tree_arg(worktree),
            "reset", "--hard", head_sha, cwd=worktree,
        )
    else:
        moved = commands._git_hardened(
            "update-ref", f"refs/heads/{branch}", head_sha,
            cwd=spec.target_root,
        )
    if moved.returncode != 0:
        log.warning(
            "issue=#%d could not put %s on %s: %s",
            issue_number, branch, head_sha, (moved.stderr or "").strip(),
        )
        return False
    log.info(
        "issue=#%d anchored %s on the reviewed head %s",
        issue_number, branch, head_sha,
    )
    return True
