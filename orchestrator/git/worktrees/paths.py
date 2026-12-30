# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Local checkout placement and issue-number recognition.

The repository-scoped `WORKTREES_DIR/<slug>/issue-<n>` is the only checkout
path attributed to an issue; a flat `WORKTREES_DIR/issue-<n>` is no configured
repository's derivation.
"""
from __future__ import annotations

import re
from pathlib import Path

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import naming as _naming

# The `issue-<n>` tail `_worktree_path` writes, matched whole and with no
# room for a leading zero: `n` is a GitHub issue number, and those start at 1
# and are written without padding. The digit run is bounded because the match
# is converted to an int, and `int()` refuses a string past its digit ceiling
# (4300 by default) by raising: eighteen digits is far past any number a
# repository issues and far short of that ceiling, so a ref carrying thousands
# of them is a name that parses to nothing rather than one that raises out of
# a read whose whole job is to fail closed.
_ISSUE_SEGMENT_RE = re.compile(r"issue-([1-9][0-9]{0,17})")


def _repo_worktrees_root(spec: _config_models.RepoSpec) -> Path:
    """Per-repo subdirectory under WORKTREES_DIR for this spec."""
    return config.WORKTREES_DIR / _naming._sanitize_slug(spec.slug)


def _worktree_path(spec: _config_models.RepoSpec, issue_number: int) -> Path:
    return _repo_worktrees_root(spec) / f"issue-{issue_number}"


def _issue_segment_number(segment: str) -> int | None:
    """The issue number an `issue-<n>` name segment carries, or None.

    The inverse of the tail `_branch_name` and `_worktree_path` build, and
    narrower than `int()`, which answers 7 for the tails of `issue-007`,
    `issue-+7`, and `issue- 7` alike -- three names nothing here published,
    each of which would arrive at a caller as a claim on issue #7. A parsed
    number does not say which repository published the name.
    """
    matched = _ISSUE_SEGMENT_RE.fullmatch(segment)
    if matched is None:
        return None
    return int(matched.group(1))
