# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The local checkout reads a per-issue artifact scan is assembled from.

Nothing here writes, fetches, or asks GitHub anything: the scan above exists to
answer from artifacts alone, so an issue nobody remembers is still found by
what it left behind.

The listing fails closed. A directory that could not be listed is answered with
`None` rather than with the empty answer it resembles, because emptiness is
what a caller spends to conclude that a repository is holding nothing. One with
an entry that would not read is answered the same way, since nothing in a short
answer says that it is short.
"""
from __future__ import annotations

import logging
from pathlib import Path
from stat import S_ISDIR

from orchestrator.config import models as _config_models
from orchestrator.git import commands
from orchestrator.git.worktrees import paths

log = logging.getLogger("orchestrator.worktree_lifecycle")


def _checkout_clone(root: Path) -> Path | None:
    """The one git directory a checkout or a clone shares, or None.

    What makes two paths the same repository: a linked worktree has a git
    directory of its own, and the store it is registered in is the parent's
    -- so the common directory is the only spelling that answers equal for a
    checkout and the clone that created it.

    Resolved against the directory the read ran in rather than asked for
    absolutely, because git answers this one relatively whenever it can and
    the two spellings would otherwise compare unequal for a healthy checkout.
    A git that will not answer and a path that will not resolve are both
    `None`.
    """
    try:
        located = commands._git_hardened(
            "rev-parse", "--git-common-dir", cwd=root,
        )
    except OSError as spawn_error:
        log.warning(
            "could not ask which repository %s belongs to: %s",
            root, spawn_error,
        )
        return None
    if located.returncode != 0:
        return None
    common_dir = (located.stdout or "").strip()
    if not common_dir:
        return None
    try:
        return (root / common_dir).resolve()
    except (OSError, RuntimeError) as resolve_error:
        log.debug(
            "could not resolve the git directory of %s: %s",
            root, resolve_error,
        )
        return None


def _issue_checkout_number(entry: Path) -> int | None:
    """The issue a directory under the worktrees root belongs to, or None.

    Two conditions, and the answer is an issue candidate only under both: the
    name is the exact one `paths` builds for that issue, and what carries it
    is a directory in its own right. The first keeps the decomposer's scratch
    checkout and a padded `issue-007` out of a scan; the second keeps out a
    file left beside the checkouts, and a symlink to a directory anywhere on
    the host.

    The mode is read with `lstat` rather than through `is_dir` / `is_symlink`,
    which suppress failures by version: Python 3.14 answers `False` for any
    `OSError`, 3.12 and 3.13 only for a small ignorable set. An entry the host
    would not let this process read raises, for the caller to refuse the whole
    root; one gone by the time its mode is read is None.
    """
    issue_number = paths._issue_segment_number(entry.name)
    if issue_number is None:
        return None
    try:
        entry_mode = entry.lstat().st_mode
    except FileNotFoundError:
        return None
    return issue_number if S_ISDIR(entry_mode) else None


def _checkout_entries(root: Path) -> tuple[int, ...]:
    """Every issue a checkout directory under `root` names.

    One pass with every `lstat` it takes inside it, so the caller's boundary
    is around the per-entry reads as well as the listing: a root that lists can
    still hold an entry whose `lstat` is refused.
    """
    numbers = (
        _issue_checkout_number(entry) for entry in sorted(root.iterdir())
    )
    return tuple(number for number in numbers if number is not None)


def _checkout_numbers(root: Path) -> frozenset[int] | None:
    """Every issue a directory directly under `root` names, or None.

    The empty set when `root` is not there at all: a directory nothing was
    ever checked out into is one with no checkouts, and that is an established
    answer rather than a failed one. Only the listing can report it missing --
    an entry that disappears while the pass walks it is dropped where it is
    read, not raised over -- so the two answers stay apart even though one
    boundary covers both reads.

    `None` is kept for everything else: a root that is there and could not be
    listed, a file sitting where it belongs, an entry whose `stat` was refused.
    """
    try:
        return frozenset(_checkout_entries(root))
    except FileNotFoundError:
        return frozenset()
    except OSError as read_error:
        log.warning(
            "could not read the checkouts under %s: %s", root, read_error,
        )
        return None


def _worktree_issue_numbers(spec: _config_models.RepoSpec) -> frozenset[int] | None:
    """`_checkout_numbers` over this repository's own checkout directory.

    Whether a directory there is a worktree of the clone is not asked here.
    """
    return _checkout_numbers(paths._repo_worktrees_root(spec))
