# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which configured repositories cannot be told apart by their checkout directory.

Every repository's checkouts hang off one `WORKTREES_DIR`, whatever clone the
repository is on, under the per-repository parent `paths._repo_worktrees_root`
derives. The path sanitizer that names that parent is lossy, so two entries
whose slugs differ only in a character it rewrites are handed one directory to
keep their checkouts in, and an `issue-<n>` in it names an issue in whichever
of them created it. What is refused over that is in
`docs/security.md#scheduled-artifact-reclamation`.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import paths

log = logging.getLogger("orchestrator.worktree_lifecycle")

_LISTED = ", "


def _slugs_by_worktrees_root(
    specs: Iterable[_config_models.RepoSpec],
) -> dict[Path, tuple[str, ...]]:
    """Group the configured slugs by the checkout directory each derives."""
    by_root: dict[Path, tuple[str, ...]] = {}
    for spec in specs:
        root = paths._repo_worktrees_root(spec)
        by_root[root] = (*by_root.get(root, ()), spec.slug)
    return by_root


def _colliding_worktree_slugs(
    specs: Iterable[_config_models.RepoSpec],
) -> tuple[str, ...]:
    """The slugs whose checkout directory is not theirs alone.

    A real `owner/name` pair sanitizes injectively, so sharing one needs a
    `REPOS` entry that GitHub could not host.
    """
    colliding: list[str] = []
    for root, slugs in _slugs_by_worktrees_root(specs).items():
        if len(slugs) > 1:
            log.warning(
                "the checkout directory %s is derived by %s; refusing to "
                "attribute anything under it to any of them",
                root, _LISTED.join(slugs),
            )
            colliding.extend(slugs)
    return tuple(sorted(colliding))
