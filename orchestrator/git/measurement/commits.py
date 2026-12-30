# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The two commits a size measurement is taken between, each proven first.

Both ends are object ids this owner establishes, never refs the count is left
to resolve for itself, because what the number is used for outlives the tick
that took it. Why the order the two are proven in is the failure contract, and
what a retry may ask for, is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("The size gate a
committed candidate passes").

Proving is a separate step from naming, since a diff that names a commit git
cannot resolve fails.
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import branch_transport, commands
from orchestrator.git.measurement.models import (
    FrozenCommit,
    MeasurementFailure,
    _BaseObject,
)
from orchestrator.git.verification import probes as verification_probes

log = logging.getLogger("orchestrator.git_plumbing")

# What a base the remote answered for -- with "" -- is reported as. The read
# succeeded, so there is no stderr to quote and nothing failed; what stopped
# the freeze is the answer itself, and an operator told only "the base could
# not be frozen" would go looking for a transport fault that never happened.
_NO_SUCH_BRANCH = "the remote does not carry that branch"

# What a fetch that wrote nothing is reported as, so a base this host still
# lacks always says something.
_FETCH_SAID_NOTHING = "the fetch reported no reason"


def _freeze_base_commit(
    spec: _config_models.RepoSpec, worktree: Path,
) -> FrozenCommit:
    """Freeze the exact commit the remote says the base branch is at.

    A read that failed and a remote that does not carry the branch are one
    answer here, `BASE_UNREADABLE`: neither establishes a commit. An id the
    remote DID name and this host cannot read comes back beside `BASE_ABSENT`
    rather than instead of it.

    Whichever way it stops, what the step said for itself comes back with the
    typed reason, already scrubbed, since the failure is reported far from the
    stderr it came from.
    """
    read = branch_transport._remote_branch_read(
        spec, worktree, spec.base_branch,
    )
    if not read.sha:
        detail = read.detail or _NO_SUCH_BRANCH
        log.warning(
            "%s: the remote would not name %s, so the base a candidate in %s "
            "is measured against could not be frozen: %s",
            spec.slug, spec.base_branch, worktree, detail,
        )
        return FrozenCommit(
            failure=MeasurementFailure.BASE_UNREADABLE, detail=detail,
        )
    base = _base_object_present(spec, worktree, read.sha)
    if base.present:
        return FrozenCommit(sha=read.sha)
    log.warning(
        "%s: base %s of %s is not in the local object store even after a "
        "fetch, so no diff can be taken against it: %s",
        spec.slug, read.sha, spec.base_branch, base.detail,
    )
    return FrozenCommit(
        sha=read.sha,
        failure=MeasurementFailure.BASE_ABSENT,
        detail=base.detail,
    )


def _base_object_present(
    spec: _config_models.RepoSpec, worktree: Path, base_sha: str,
) -> _BaseObject:
    """Whether the frozen base is readable here, fetching once if it is not.

    The remote's tip is routinely an id this clone has not fetched yet: the
    base moves on its own between the tick's fetch and the measurement.
    The fetch lands in `target_root`, whose object store this linked worktree
    shares, so what it brings is readable from the checkout the diff is taken
    in. Its exit status is deliberately not the answer: a fetch that reported
    success without bringing this commit leaves the caller exactly where a
    failed one does, so the store is asked again either way.

    What the fetch SAID is kept for an object still absent: a caller left with a
    bare "no" cannot tell a network that was down from a branch the remote
    rewrote.
    """
    if verification_probes._commit_present(worktree, base_sha):
        return _BaseObject(present=True)
    fetched = branch_transport._authed_target_fetch(spec, spec.base_branch)
    if verification_probes._commit_present(worktree, base_sha):
        return _BaseObject(present=True)
    return _BaseObject(
        detail=commands._first_reported_line(fetched.stderr or "")
        or _FETCH_SAID_NOTHING,
    )


def _prove_candidate_commit(worktree: Path, revision: str) -> FrozenCommit:
    """Resolve `revision` to the one commit id a measurement may name.

    Resolving comes first: `--verify` makes git answer with exactly one id or
    with nothing, and `--end-of-options` keeps a revision that begins with a
    dash from being read as a flag.

    Being a commit this repository holds is the second, and it is asked by
    peeling rather than by looking the id up as it stands. Two answers come out
    of that one step. An id whose object is missing cannot be peeled, which is
    the reading a SHA recorded on another host produces: git resolves a full
    object id to itself whether or not this repository has ever seen it, so it
    comes back from the first step looking exactly like a commit. An annotated
    tag that IS here peels to the commit it names, so what gets recorded is the
    work rather than a label that can be moved or deleted.

    An id that resolved and would not peel comes back BESIDE its failure, the
    way an absent base does. A revision that would not
    resolve at all names nothing, and comes back naming nothing.
    """
    resolved = commands._git_hardened(
        "rev-parse", "--verify", "--end-of-options", revision, cwd=worktree,
    )
    named = (resolved.stdout or "").strip()
    if resolved.returncode != 0 or not named:
        log.warning(
            "candidate revision %r does not resolve in %s: %s",
            revision, worktree, (resolved.stderr or "").strip(),
        )
        return FrozenCommit(failure=MeasurementFailure.CANDIDATE_UNREADABLE)
    peeled = commands._git_hardened(
        "rev-parse", "--verify", "--end-of-options", f"{named}^{{commit}}",
        cwd=worktree,
    )
    candidate_sha = (peeled.stdout or "").strip()
    if peeled.returncode != 0 or not candidate_sha:
        log.warning(
            "candidate %s is not a commit %s can read, so its size cannot be "
            "measured here: %s",
            named, worktree, (peeled.stderr or "").strip(),
        )
        return FrozenCommit(
            sha=named, failure=MeasurementFailure.CANDIDATE_ABSENT,
        )
    return FrozenCommit(sha=candidate_sha)
