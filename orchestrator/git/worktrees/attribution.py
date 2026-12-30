# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which configured repository an issue branch belongs to, and which issue.

A name is attributed only when a spec's own `naming._branch_name` produces it
character for character, and one several specs derive is attributed to none of
them (`docs/security.md#scheduled-artifact-reclamation`).

The refusal costs one thing -- a branch this scan will not report -- and the
alternative costs more: a branch attributed to the wrong repository is one a
caller acts on against the wrong GitHub issue.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import checkout_attribution, naming as _naming, paths

log = logging.getLogger("orchestrator.worktree_lifecycle")

_REF_SEPARATOR = "/"

# How a refusal lists the several things it will not choose between.
_LISTED = ", "

# One repository's branches, keyed by the issue they name. A tuple because the
# candidate it feeds holds its branches as one, and it carries at most the
# issue's own current-layout name.
IssueBranches = dict[int, tuple[str, ...]]

# What one listing's branches say about the repositories sharing a clone.
AttributedIssues = dict[_config_models.RepoSpec, IssueBranches]


def _matching_owners(
    branch: str,
    issue_number: int,
    specs: tuple[_config_models.RepoSpec, ...],
) -> tuple[_config_models.RepoSpec, ...]:
    """Every one of `specs` whose own derivation produces `branch`.

    More than one is the sanitizer collision, for the caller to refuse.
    """
    return tuple(
        spec for spec in specs
        if _naming._branch_name(spec, issue_number) == branch
    )


def _branch_attribution(
    branch: str, specs: tuple[_config_models.RepoSpec, ...],
) -> tuple[_config_models.RepoSpec, int] | None:
    """The repository and issue one branch belongs to, or None.

    None covers three different artifacts, deliberately answered the same
    way: a name carrying no readable issue number, a name no configured
    repository publishes, and a name more than one of them could. Only the
    last is worth an operator's attention -- the other two are names no entry
    in `specs` derives, left for manual disposition.
    """
    issue_number = paths._issue_segment_number(
        branch.rsplit(_REF_SEPARATOR, 1)[-1],
    )
    if issue_number is None:
        log.debug("local branch %r names no issue; leaving it alone", branch)
        return None
    owners = _matching_owners(branch, issue_number, specs)
    if len(owners) > 1:
        log.warning(
            "local branch %r could belong to any of %s; refusing to "
            "attribute it rather than charging one of them for it",
            branch, _LISTED.join(spec.slug for spec in owners),
        )
        return None
    if not owners:
        log.debug(
            "local branch %r belongs to no configured repository; leaving "
            "it alone", branch,
        )
        return None
    return owners[0], issue_number


def _record_attribution(
    owned: AttributedIssues,
    attribution: tuple[_config_models.RepoSpec, int],
    branch: str,
) -> None:
    """File one attributed branch under the repository and issue it names.

    One name per issue, because an attributed name is that issue's single
    derivation: a ref store lists it at most once.
    """
    spec, issue_number = attribution
    owned.setdefault(spec, {})[issue_number] = (branch,)


def _attributed_issues(
    branches: Iterable[str], specs: tuple[_config_models.RepoSpec, ...],
) -> AttributedIssues:
    """Group one listing's orchestrator branches by repository and issue.

    A repository with no branch of its own is absent from the answer rather
    than present with an empty entry.
    """
    owned: AttributedIssues = {}
    for branch in branches:
        attribution = _branch_attribution(branch, specs)
        if attribution is not None:
            _record_attribution(owned, attribution, branch)
    return owned


def _shared_branch(
    spec: _config_models.RepoSpec,
    issue_number: int,
    specs: Iterable[_config_models.RepoSpec],
) -> bool:
    """Whether another spec among `specs` derives this issue's branch name too.

    `spec` itself is always a claimant, whether or not `specs` lists it.
    """
    claimants = (
        spec, *(other for other in specs if other.slug != spec.slug),
    )
    branch = _naming._branch_name(spec, issue_number)
    owners = _matching_owners(branch, issue_number, claimants)
    if len(owners) < 2:
        return False
    log.warning(
        "branch %r could belong to any of %s; refusing to attribute it "
        "rather than charging one of them for it",
        branch, _LISTED.join(owner.slug for owner in owners),
    )
    return True


def _sole_claimant(
    spec: _config_models.RepoSpec,
    issue_number: int,
    configured: Iterable[_config_models.RepoSpec],
) -> bool:
    """Whether this issue's current-layout branch and checkout are `spec`'s alone.

    False where another configured entry derives the same branch name or is
    handed the same checkout directory. Either makes the issue's artifacts
    nobody's, so a caller about to delete them leaves them instead. `spec`
    itself is always a claimant, whether or not the configuration lists it.
    """
    claimants = (
        spec, *(other for other in configured if other.slug != spec.slug),
    )
    if _shared_branch(spec, issue_number, claimants):
        return False
    colliding = checkout_attribution._colliding_worktree_slugs(claimants)
    return spec.slug not in colliding
