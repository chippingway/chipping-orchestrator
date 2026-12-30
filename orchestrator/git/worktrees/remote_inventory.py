# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read and attribute published issue branches for the maintenance scan.

A remote that cannot be listed refuses the whole repository. Branch ownership
uses every spec sharing the clone, including specs whose local inventory was
refused (`_group_published`).
"""
from __future__ import annotations

import logging

from orchestrator.config import models as _config_models
from orchestrator.git import ref_discovery
from orchestrator.git.worktrees import (
    attribution,
    inventory_roots as _inventory_roots,
)

log = logging.getLogger("orchestrator.worktree_lifecycle")

# The namespace `branch_probes._ORCHESTRATOR_BRANCH_REFS` names, in the pattern
# form `ls-remote` matches by (`ref_discovery._remote_ref_listing`). The listing
# carries every name under it, flat ones included, and the attribution keeps
# only the ones a configured entry derives.
_ORCHESTRATOR_REMOTE_REFS = "refs/heads/orchestrator/*"

_REMOTE_BRANCH_PREFIX = "refs/heads/"

# What the remote carries, by the repository that published it and the issue it
# names: the remote-side counterpart of the clone's own attributed listing.
PublishedBranches = dict[_config_models.RepoSpec, attribution.IssueBranches]


def _remote_orchestrator_branches(
    spec: _config_models.RepoSpec,
) -> tuple[str, ...] | None:
    """Every branch this repository's remote carries under the owned namespace.

    Named without `refs/heads/`; a refname the listing reports outside it is
    not a branch and is left out rather than trimmed into one.

    `None` when the remote would not answer, which is not the empty tuple a
    repository whose branches have all been deleted gives. The read runs in the
    clone, for the reason `credentials._TokenOperation` gives.

    The boundary around it is total (`discovery._maintenance_candidates`): what
    the listing raises, as `credentials._TokenOperation.admitted` can, is
    answered `None` too.
    """
    try:
        listed = ref_discovery._remote_ref_names(
            spec, spec.target_root, pattern=_ORCHESTRATOR_REMOTE_REFS,
        )
    except Exception:
        log.warning(
            "could not ask %s what it still carries under the orchestrator "
            "namespace", spec.slug, exc_info=True,
        )
        return None
    if listed is None:
        log.warning(
            "could not list what %s still carries under the orchestrator "
            "namespace; leaving its artifacts alone", spec.slug,
        )
        return None
    return tuple(
        refname[len(_REMOTE_BRANCH_PREFIX):] for refname in listed
        if refname.startswith(_REMOTE_BRANCH_PREFIX)
    )


def _remote_issue_branches(
    spec: _config_models.RepoSpec, root_specs: tuple[_config_models.RepoSpec, ...],
) -> attribution.IssueBranches | None:
    """Which of this remote's branches belong to this repository, by issue.

    A name several entries on the clone derive stays nobody's: the remote
    says which repository the branch was pushed to, and nothing says which of
    the entries sharing a clone created it. A name attributed to a SIBLING is
    dropped, since what this remote carries is evidence about this repository.
    """
    listed = _remote_orchestrator_branches(spec)
    if listed is None:
        return None
    owned = attribution._attributed_issues(listed, root_specs)
    return owned.get(spec, {})


def _group_published(
    root_specs: tuple[_config_models.RepoSpec, ...], refused: frozenset[str],
) -> tuple[PublishedBranches, frozenset[str]]:
    """What the remotes of the repositories on one clone carry, and whose would not say.

    One listing per repository rather than per clone, because entries sharing a
    clone do not share a remote: two `REPOS` entries over a single checkout can
    be a public and a private repository, and asking one of them what the other
    holds would attribute a branch to a repository that never carried it.

    A repository the local scan already refused is not listed for, and stays a
    claimant (`inventory._root_inventory`).
    """
    listed = {
        spec: _remote_issue_branches(spec, root_specs)
        for spec in root_specs if spec.slug not in refused
    }
    return (
        {
            spec: branched for spec, branched in listed.items()
            if branched is not None
        },
        frozenset(
            spec.slug for spec, branched in listed.items()
            if branched is None
        ),
    )


def _published_branches(
    grouped: _inventory_roots.CloneGroups, refused: frozenset[str],
) -> tuple[PublishedBranches, frozenset[str]]:
    """`_group_published` over every clone at once."""
    published: PublishedBranches = {}
    unreachable: frozenset[str] = frozenset()
    for root_specs in grouped.values():
        listed, missed = _group_published(root_specs, refused)
        published.update(listed)
        unreachable |= missed
    return published, unreachable


def _remote_half(
    configured: tuple[_config_models.RepoSpec, ...], refused: frozenset[str],
) -> tuple[PublishedBranches, frozenset[str]]:
    """What every reachable remote carries, and who is left out of the answer.

    The clone grouping is taken again here rather than threaded through the
    local inventory, a record that exists to describe a host.
    """
    grouped, _unresolved = _inventory_roots._specs_by_clone(configured)
    published, unreachable = _published_branches(grouped, refused)
    return published, refused | unreachable
