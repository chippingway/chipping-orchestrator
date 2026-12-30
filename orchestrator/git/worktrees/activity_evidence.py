# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether a checkout has been quiet long enough for artifact maintenance.

The checkout, index, and HEAD reflog all matter: activity in any one of them
keeps the directory, and an unreadable timestamp cannot establish quiet. The gate
this answers is in `docs/configuration.md#cadence-and-budgets` ("What clears
a candidate, and what keeps it").
"""
from __future__ import annotations

import logging
from collections.abc import Iterable
from pathlib import Path

from orchestrator.git.worktrees import (
    evidence_reads as _evidence_reads,
)
from orchestrator.git.worktrees.models import ProbeAnswer

log = logging.getLogger("orchestrator.worktree_lifecycle")


# The two files in a checkout's own git directory whose timestamps are evidence
# somebody worked in that tree: its index, and its HEAD's reflog where git keeps
# one (`_last_touched`).
_INDEX = "index"

_HEAD_REFLOG = "logs/HEAD"


def _checkout_git_dir(worktree: Path) -> Path | None:
    """The git directory this checkout keeps for itself, or None.

    Its OWN, not the store it shares: a linked worktree has a directory under
    the parent's `worktrees/` holding the HEAD, the index, and the reflog that
    belong to that tree alone. `None` when git would not say.
    """
    located = _evidence_reads._hardened_read(worktree, "rev-parse", "--absolute-git-dir")
    if located is None or located.returncode != 0:
        return None
    git_dir = (located.stdout or "").strip()
    return Path(git_dir) if git_dir else None


def _last_touched(paths_touched: Iterable[Path]) -> float | None:
    """The newest modification time among some paths, or None if one refused or none is there.

    A path that is not there contributes nothing rather than failing the read:
    a checkout added with `core.logAllRefUpdates` off can have no reflog, and its
    absence says nothing at all about when the tree was last worked in. Any
    OTHER refusal answers `None`, since a reading that could not be taken must
    not come back as the newest timestamp it did collect.
    """
    newest = None
    for path in paths_touched:
        try:
            touched = path.lstat().st_mtime
        except FileNotFoundError:
            continue
        except OSError as read_error:
            log.debug("could not read when %s was touched: %s", path, read_error)
            return None
        newest = touched if newest is None else max(newest, touched)
    return newest


def _quiet_checkout(worktree: Path, since: float) -> ProbeAnswer:
    """Whether this checkout PROVED no timestamp read here is past `since`.

    Work in the tree moves the directory's own where it makes, renames, or removes
    an entry at the top, which a commit need not do, so the index and the reflog
    are read beside it. An unstaged edit deeper in need not move any of the three.

    `REFUTED` is one of them past `since`. `UNREADABLE` is a host that would
    not say, a git directory that could not be located included.
    """
    git_dir = _checkout_git_dir(worktree)
    if git_dir is None:
        log.debug("could not locate the git directory of %s", worktree)
        return ProbeAnswer.UNREADABLE
    touched = _last_touched((
        worktree, git_dir / _INDEX, git_dir / _HEAD_REFLOG,
    ))
    if touched is None:
        return ProbeAnswer.UNREADABLE
    if touched > since:
        return ProbeAnswer.REFUTED
    return ProbeAnswer.CONFIRMED
