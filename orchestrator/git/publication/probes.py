# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Branch geometry: distance from a remote tip, and the fork point behind it."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import commands

# What a count names when the caller froze nothing: the checkout's own head,
# re-resolved by every command that reads it.
_CHECKOUT_HEAD = "HEAD"


@dataclass(frozen=True)
class _BranchDivergence:
    """Where a checkout stands against the remote tip it was compared with.

    The counts are a claim about `tip`, the commit the ref was resolved to
    once: a push licensed by them and pinned to `tip` cannot be proved against
    one head and leased against another.

    `readable` is False for a ref nothing could resolve, a comparison git
    refused, and a count in a shape this cannot parse, whose zeros are not
    those of an in-sync branch.
    """

    tip: str = ""
    ahead: int = 0
    behind: int = 0
    readable: bool = False

    @classmethod
    def taken(
        cls,
        spec: _config_models.RepoSpec,
        worktree: Path,
        branch: str,
        revision: str = _CHECKOUT_HEAD,
    ) -> _BranchDivergence:
        """Resolve `<remote>/<branch>` once, then count `revision` against it.

        The ref is as fresh as the caller's last fetch of it. Over the default
        `revision`, a commit landing mid-probe leaves the counts describing one
        commit while everything taken afterwards describes another; an immutable
        id closes that window.
        """
        tip = cls._resolved_tip(spec, worktree, branch)
        if not tip:
            return cls()
        return cls._counted_against(worktree, tip, revision)

    @classmethod
    def _resolved_tip(
        cls, spec: _config_models.RepoSpec, worktree: Path, branch: str,
    ) -> str:
        """The commit the fetched remote-tracking ref names, or "".

        Read from the ref rather than from the remote: asking the remote
        again would answer about a different moment than the caller's fetch.
        """
        resolved = commands._git_hardened(
            "rev-parse", f"refs/remotes/{spec.remote_name}/{branch}",
            cwd=worktree,
        )
        if resolved.returncode != 0:
            return ""
        return (resolved.stdout or "").strip()

    @classmethod
    def _counted_against(
        cls, worktree: Path, tip: str, revision: str,
    ) -> _BranchDivergence:
        """`revision`'s distance from one immutable commit, or an unreadable one.

        `ahead` counts the commits `revision` reaches and the tip does not, and
        `behind` those the tip reaches and it does not.
        """
        counted = commands._git_hardened(
            "rev-list", "--left-right", "--count",
            f"{tip}...{revision}", "--",
            cwd=worktree,
        )
        if counted.returncode != 0:
            return cls()
        parts = (counted.stdout or "").strip().split()
        if len(parts) != 2:
            return cls()
        try:
            distance = [int(part) for part in parts]
        except ValueError:
            return cls()
        # `rev-list --left-right` reports the left side first, which is the
        # tip: what it has and the revision does not is `behind`.
        return cls(
            tip=tip, ahead=distance[1], behind=distance[0], readable=True,
        )


def _branch_divergence(
    spec: _config_models.RepoSpec,
    worktree: Path,
    branch: str,
    revision: str = _CHECKOUT_HEAD,
) -> _BranchDivergence:
    """How far `revision` stands from the fetched tip of `branch`, as `_BranchDivergence.taken`."""
    return _BranchDivergence.taken(spec, worktree, branch, revision)


def _fork_point(spec: _config_models.RepoSpec, worktree: Path, revision: str) -> str:
    """The commit `<remote>/<base>` and one revision last had in common, or "".

    The base a contribution is read over: a three-dot range against the base
    branch resolves to exactly this commit.

    Empty is a base nothing established: a base ref nothing fetched, a revision
    this host does not hold, two histories with no ancestor between them. A
    contribution fingerprinted over it would mean nothing.
    """
    read = commands._git_hardened(
        "merge-base", f"{spec.remote_name}/{spec.base_branch}", revision,
        cwd=worktree,
    )
    if read.returncode != 0:
        return ""
    return (read.stdout or "").strip()
