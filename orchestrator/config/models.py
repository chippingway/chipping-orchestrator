# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Repository-configuration data types.

``RepoSpec`` is the per-repo identity threaded through the workflow;
``RepoEnvEntry`` is the intermediate record produced while tokenizing one
``REPOS`` entry.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RepoSpec:
    """Per-repo identity threaded through the workflow.

    Each workflow tick carries its repository identity explicitly so several
    repositories can run in one process without mutating global settings.

    `remote_name` is the name of the git remote in `target_root` that points
    at this repo on GitHub.

    `parallel_limit` caps this repo's cap-counted handlers in flight; which
    are exempt, and why, is in `docs/configuration.md#parallel-processing`.
    """

    slug: str
    target_root: Path
    base_branch: str
    remote_name: str = "origin"
    parallel_limit: int = 1


@dataclass(frozen=True)
class RepoEnvEntry:
    """Required fields and raw options from one ``REPOS`` entry."""

    entry_no: int
    slug: str
    target_root: str
    base_branch: str
    remote_name: str
    parallel_limit_raw: str | None
