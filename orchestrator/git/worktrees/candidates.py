# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Local artifact inventory and the candidates discovered across host and remote.

These records carry discovery evidence only. What makes a branch or a checkout
a candidate is in `docs/security.md#scheduled-artifact-reclamation`.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from orchestrator.config import models as _config_models


@dataclass(frozen=True)
class IssueArtifacts:
    """The orchestrator-owned artifacts one issue left in one repository.

    Either half may be empty, and a scan reports no issue with both empty.

    Each half holds at most the one name the current layout derives for the
    issue -- `paths._worktree_path` and `naming._branch_name` -- and is a
    tuple so an absent artifact is the empty one rather than a sentinel.
    """

    spec: _config_models.RepoSpec
    issue_number: int
    worktrees: tuple[Path, ...]
    branches: tuple[str, ...]


@dataclass(frozen=True)
class ArtifactInventory:
    """Every issue one scan attributed, and the repositories it would not answer for.

    `refused` names the slugs whose picture this scan does not stand behind:
    a ref store or worktrees root it could not read, or a checkout directory
    another entry derives too. Their issues are left out
    entirely rather than reported in part, because a partial list of one
    repository's artifacts is indistinguishable from a complete one.

    `issues` is ordered by slug and then issue number, and `refused` by slug,
    so two scans of an unchanged host produce equal answers.
    """

    issues: tuple[IssueArtifacts, ...]
    refused: tuple[str, ...]


class CandidateLayout(StrEnum):
    """Where a candidate's current-layout artifacts were found.

    `CURRENT` is one this host still holds a checkout or branch
    for; `REMOTE_ONLY` is one whose branch only the remote still carries,
    which leaves an operator nothing on this host to look at.
    """

    CURRENT = "current"
    REMOTE_ONLY = "remote_only"


@dataclass(frozen=True)
class MaintenanceCandidate:
    """One issue's artifacts, and where the discovery found them.

    The layout is read where what the clone holds and what the remote does are
    still apart: `artifacts` spells the two alike, so it cannot say which of
    them a branch with no checkout beside it came from, and a finished teardown
    has taken the branch itself.
    """

    artifacts: IssueArtifacts
    layout: CandidateLayout


@dataclass(frozen=True)
class MaintenanceScan:
    """Every candidate the discovery found, and what it will not answer for.

    `refused` widens `ArtifactInventory.refused` by the repositories whose
    remote listing could not be read.

    `candidates` is ordered by slug and then issue number, so two discoveries
    of an unchanged host and remote produce equal answers.
    """

    candidates: tuple[MaintenanceCandidate, ...]
    refused: tuple[str, ...]
