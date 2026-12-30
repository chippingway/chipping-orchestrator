# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Tri-state commit-tip reads and remote-backed containment proofs.

Local tracking refs cannot prove publication: what a branch or the base is
published at is asked of the remote itself."""
from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import branch_transport
from orchestrator.git.worktrees import evidence_reads as _evidence_reads
from orchestrator.git.worktrees.models import BranchTip, ProbeAnswer

log = logging.getLogger("orchestrator.worktree_lifecycle")


# The exit status git answers no with, as opposed to one that means it could not
# answer. Which commands spell it so is on `verification.objects._ABSENT_STATUS`.
_GIT_NEGATIVE = 1

_LOCAL_REF_PREFIX = "refs/heads/"

# What every tip read asks for: the object id, or silence and an exit status
# that says which kind of no this is. Without `--quiet` a ref that does not
# resolve is a complaint on stderr and exit 128, which is the status a
# repository that would not open answers with -- and the two must not arrive
# as one.
_VERIFY_QUIETLY = ("--verify", "--quiet")

_HEAD = "HEAD"


def _resolved_tip(
    resolved: subprocess.CompletedProcess | None, subject: str,
) -> BranchTip:
    """What one `rev-parse --verify --quiet` established, in three answers.

    Every caller here names a ref in full or names `HEAD`, so a branch named
    like an option cannot be read as one and a branch sharing a tag's name
    cannot be resolved to the tag instead. An exit of 0 with nothing on stdout
    is answered as a failure.
    """
    if resolved is None:
        return BranchTip(answer=ProbeAnswer.UNREADABLE)
    if resolved.returncode == _GIT_NEGATIVE:
        return BranchTip(answer=ProbeAnswer.REFUTED)
    tip_sha = (resolved.stdout or "").strip()
    if resolved.returncode != 0 or not tip_sha:
        log.debug(
            "could not resolve %s: %s",
            subject, (resolved.stderr or "").strip(),
        )
        return BranchTip(answer=ProbeAnswer.UNREADABLE)
    return BranchTip(answer=ProbeAnswer.CONFIRMED, sha=tip_sha)


def _local_branch_tip(spec: _config_models.RepoSpec, branch: str) -> BranchTip:
    """The commit one local branch in this clone stands on."""
    ref = f"{_LOCAL_REF_PREFIX}{branch}"
    return _resolved_tip(
        _evidence_reads._clone_read(spec, "rev-parse", *_VERIFY_QUIETLY, ref),
        f"{ref} in {spec.target_root}",
    )


def _checkout_tip(worktree: Path) -> BranchTip:
    """The commit this checkout's HEAD stands on.

    What removing the checkout would take with it. A linked worktree keeps a
    HEAD and a reflog of its own, and when no ref reaches a commit they name,
    those two can be all that keeps it reachable. The removal takes both.

    `REFUTED` is a HEAD that names no commit, as when its branch was deleted out
    from under a live checkout, which git permits through `update-ref`: the
    symbolic ref is still there and still spells this issue's branch, so every
    reading of WHOSE checkout it is comes back the same, and only resolving it
    says that what it holds cannot be named.
    """
    return _resolved_tip(
        _evidence_reads._hardened_read(worktree, "rev-parse", *_VERIFY_QUIETLY, _HEAD),
        f"HEAD in {worktree}",
    )


def _published_tip(spec: _config_models.RepoSpec, branch: str) -> BranchTip:
    """What the REMOTE says one branch is at, ignoring every local ref.

    The evidence a reclaim is entitled to lean on. Read off the local
    `refs/remotes/<remote>/<branch>` instead, which `ref_transport` says proves
    nothing, a branch that was never pushed anywhere could read as one the
    remote agrees with, and a base repointed onto an agent's own tip as a base
    that carries its work.

    `REFUTED` is the remote answering that it does not carry this branch. The
    read runs in the clone, for the reason `credentials._TokenOperation` gives.

    The transport answers with `None` for the failures it recognizes and
    raises for others, as `credentials._TokenOperation.admitted` can. The
    boundary answers those as `UNREADABLE` too.
    """
    try:
        published = branch_transport._remote_branch_tip(
            spec, spec.target_root, branch,
        )
    except Exception:
        log.warning(
            "could not ask the remote what %r is at from %s",
            branch, spec.target_root, exc_info=True,
        )
        return BranchTip(answer=ProbeAnswer.UNREADABLE)
    if published is None:
        return BranchTip(answer=ProbeAnswer.UNREADABLE)
    if not published:
        return BranchTip(answer=ProbeAnswer.REFUTED)
    return BranchTip(answer=ProbeAnswer.CONFIRMED, sha=published)


def _base_contains(
    spec: _config_models.RepoSpec, base: BranchTip, revision: str,
) -> ProbeAnswer:
    """Whether the base the remote named already carries `revision`.

    The base is the remote's own answer (`_published_tip`), so no local
    tracking ref an agent can write decides this.

    The comparison itself is local, between two object ids, and the hardened
    envelope keeps replacement refs and the graft file, which change what a
    commit's parents read as, out of it.

    `REFUTED` is git's own no. Anything else -- a base the remote did not name,
    a base commit this clone has not fetched, a revision it cannot resolve, a
    repository that would not open -- is `UNREADABLE`.
    """
    if base.answer is not ProbeAnswer.CONFIRMED:
        return ProbeAnswer.UNREADABLE
    contained = _evidence_reads._clone_read(
        spec, "merge-base", "--is-ancestor", revision, base.sha,
    )
    if contained is None:
        return ProbeAnswer.UNREADABLE
    if contained.returncode == 0:
        return ProbeAnswer.CONFIRMED
    if contained.returncode == _GIT_NEGATIVE:
        return ProbeAnswer.REFUTED
    log.debug(
        "could not measure %s against %s in %s: %s",
        revision, base.sha, spec.target_root, (contained.stderr or "").strip(),
    )
    return ProbeAnswer.UNREADABLE
