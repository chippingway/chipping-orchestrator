# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The three teardown steps a maintenance pass spends a proof on.

The remote and local deletes name the proven commit, and git refuses one over a branch that
moved. The checkout's removal names none (`_remove_recognized_worktree`). Why the remote
delete is leased, and what else bounds the pass, is
in `docs/security.md#scheduled-artifact-reclamation`.

Every step's boundary is total (`maintenance._maintained_candidates`): an
exception out of one is answered as "not gone", with the reason in the log.
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import commands, locks, ref_transport

log = logging.getLogger("orchestrator.worktree_lifecycle")

_LOCAL_REF_PREFIX = "refs/heads/"

# Unforced by design and not by omission (`_remove_recognized_worktree`).
_WORKTREE_REMOVE = ("worktree", "remove")

# The deletion that states what the caller established the ref was at, and
# refuses to follow a symbolic ref of that name to somewhere else.
_REF_DELETE = ("update-ref", "--no-deref", "-d")


def _still_there(worktree: Path) -> bool:
    """Whether anything is still at the path this checkout was found at.

    `lstat` rather than `exists`, so a symlink left where the checkout was
    answers for itself instead of for whatever it points at -- and so a host
    that will not answer at all is not read as an absence.
    """
    try:
        worktree.lstat()
    except FileNotFoundError:
        return False
    except OSError as read_error:
        log.warning(
            "could not read the checkout %s before removing it: %s",
            worktree, read_error,
        )
    return True


def _remove_recognized_worktree(
    spec: _config_models.RepoSpec, worktree: Path,
) -> bool:
    """Remove one recognized checkout, without forcing anything.

    True when the checkout is no longer on this host, an absence included. Git
    refuses a tree its own removal check finds modified or untracked paths in, which
    can miss one `status._worktree_status` names, and does NOT refuse over a clean commit
    made since or a path the repository's own ignore rules cover.
    """
    if not _still_there(worktree):
        return True
    try:
        with locks._target_root_lock(spec.target_root):
            removed = commands._git_hardened(
                *_WORKTREE_REMOVE, str(worktree), cwd=spec.target_root,
            )
    except Exception:
        log.warning(
            "could not run the removal of the checkout %s",
            worktree, exc_info=True,
        )
        return False
    if removed.returncode != 0:
        log.warning(
            "the checkout %s was not removed: %s",
            worktree, (removed.stderr or "").strip(),
        )
        return False
    return True


def _delete_remote_branch_at(
    spec: _config_models.RepoSpec, branch: str, tip_sha: str,
) -> bool:
    """Delete one branch on the remote, leased to the commit that was proved.

    Answers as `ref_transport._delete_remote_ref` does, and an exception out of it
    is logged and answered False. The push runs in the clone, for the reason
    `credentials._TokenOperation` gives.
    """
    try:
        return ref_transport._delete_remote_ref(
            spec,
            spec.target_root,
            ref=f"{_LOCAL_REF_PREFIX}{branch}",
            expected=tip_sha,
        )
    except Exception:
        log.warning(
            "could not ask the remote to let go of %r at %s",
            branch, tip_sha, exc_info=True,
        )
        return False


def _delete_local_ref_at(
    spec: _config_models.RepoSpec, branch: str, tip_sha: str,
) -> bool:
    """Delete one local branch, only while it still stands on the proved commit.

    False on every answer that is not git's own success, the missing ref
    included: the caller reads what the branch is at first, and an absence is
    its answer to give.
    """
    ref = f"{_LOCAL_REF_PREFIX}{branch}"
    try:
        with locks._target_root_lock(spec.target_root):
            deleted = commands._git_hardened(
                *_REF_DELETE, ref, tip_sha, cwd=spec.target_root,
            )
    except Exception:
        log.warning(
            "could not run the deletion of %s in %s",
            ref, spec.target_root, exc_info=True,
        )
        return False
    if deleted.returncode != 0:
        log.warning(
            "%s was not deleted at %s: %s",
            ref, tip_sha, (deleted.stderr or "").strip(),
        )
        return False
    return True
