# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Where the worktree root defaults to.

``default_worktrees_dir`` places the worktree root by the first configured
target's path alone; what that default follows is in
``docs/configuration.md#workspace-and-agent-identity``.
"""
from __future__ import annotations

import os
from pathlib import Path

_WORKTREES_DIR_NAME = "wt-orchestrator"


def default_worktrees_dir(first_target: Path, *, from_repos: bool) -> Path:
    """``wt-orchestrator`` in the parent of the first configured target's path.

    A ``REPOS`` target is made absolute first, so a ``.`` entry still puts the
    root beside that checkout rather than inside it. That is lexical: no
    symlink is resolved, and a ``..`` drops the name before it, a symlink's
    included. ``TARGET_REPO_ROOT`` is taken exactly as
    spelled, relative or through a symlink, so ``.`` puts the root inside the
    checkout: made absolute, it would move the root its worktrees and host
    locks already sit under.
    """
    if from_repos:
        return Path(os.path.abspath(first_target)).parent / _WORKTREES_DIR_NAME
    return first_target.parent / _WORKTREES_DIR_NAME
