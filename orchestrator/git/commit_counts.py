# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many commits one revision range holds.

It is read under the hardened envelope
(`docs/architecture.md#hardened-local-git-gitcommands_git_hardened`), which is
what keeps the number about the commits the range names: a replacement ref or
a graft planted in the clone would otherwise add commits to the walk or cut
them out of it.
"""
from __future__ import annotations

from pathlib import Path

from orchestrator.git import commands


def _commit_count(
    checkout: Path, commit_range: str, *, raises_malformed: bool = False,
) -> int | None:
    """How many commits `commit_range` holds in `checkout`, or None where git gave no number.

    A walk that exits non-zero and output that is not a number are both None,
    so neither reads as a range of no commits. Empty output is zero. What an
    unread count means is the caller's to decide, and `raises_malformed` is for
    one that has to tell the two apart: output that is not a number raises
    `ValueError` there, and a walk that exits non-zero is still None.
    """
    counted = commands._git_hardened("rev-list", "--count", commit_range, cwd=checkout)
    if counted.returncode != 0:
        return None
    try:
        return int((counted.stdout or "").strip() or 0)
    except ValueError:
        if raises_malformed:
            raise
        return None
