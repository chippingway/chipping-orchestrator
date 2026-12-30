# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Group configured repositories by the ref store whose local artifacts they share.

A group is one git common directory, whatever path each entry reaches it by:
two targets that are linked worktrees of one repository read and write the
same branches. An entry whose store cannot be identified is refused and still
counted a claimant on every store (`inventory._root_inventory`).
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import probes

log = logging.getLogger("orchestrator.worktree_lifecycle")

# The specs on each ref store a scan reads, keyed by the git common directory
# they share: one group is one store, and everyone in it is a claimant to what
# that store holds.
CloneGroups = dict[Path, tuple[_config_models.RepoSpec, ...]]


def _ref_store(spec: _config_models.RepoSpec) -> Path | None:
    """The git common directory this spec's clone keeps its refs in, or None.

    `None` when the store cannot be read at all -- a path that will not
    resolve, a git that cannot be run, a directory that is no repository --
    rather than an exception (`discovery._maintenance_candidates`).
    """
    store = probes._checkout_clone(spec.target_root)
    if store is None:
        log.warning(
            "could not tell which repository %s is configured at (%s); "
            "refusing it and counting it a claimant on every clone",
            spec.slug, spec.target_root,
        )
    return store


def _specs_by_clone(
    specs: Sequence[_config_models.RepoSpec],
) -> tuple[CloneGroups, tuple[str, ...]]:
    """The specs grouped by the ref store they share, and whose store did not read.

    Grouped on the git common directory, so entries reaching one store by
    different paths land in one group, where a branch name two of them derive
    is ambiguous between them, instead of separate groups each claiming that
    branch for itself. An entry whose store would not read is in every group
    and in the second half of the answer.
    """
    grouped: CloneGroups = {}
    unresolved: list[_config_models.RepoSpec] = []
    for spec in specs:
        store = _ref_store(spec)
        if store is None:
            unresolved.append(spec)
        else:
            grouped[store] = (*grouped.get(store, ()), spec)
    return (
        {store: (*members, *unresolved) for store, members in grouped.items()},
        tuple(unread.slug for unread in unresolved),
    )
