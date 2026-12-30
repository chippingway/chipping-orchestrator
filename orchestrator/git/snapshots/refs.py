# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Creating, proving, and reclaiming one immutable snapshot ref.

A ref outside the namespace is refused before the remote is asked anything. What
is never overwritten, what a delete is leased at, and why this host's copy goes
ahead of the remote ref are in `docs/security.md#the-snapshot-ref-namespace`. Why
proving a ref is a fetch and not a read is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a cleared split
actually does").
"""
from __future__ import annotations

import logging
from enum import Enum
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import branch_transport, locks, ref_transport
from orchestrator.git.snapshots import mirrors as _mirrors, namespace

log = logging.getLogger("orchestrator.git_plumbing")

# The lease that says the ref must not exist yet, which is the only lease a
# create may run under.
_ABSENT_LEASE = ""

class SnapshotOutcome(Enum):
    """What one snapshot operation established.

    `MISMATCH` is a ref holding something other than the candidate, or one
    fetched back that did not resolve here. `UNREADABLE` is a remote reading
    that established nothing, so no verdict about the ref. `REFUSED` is a step
    not taken or not confirmed.

    A plain `Enum` rather than a `StrEnum`: nothing here is written to a pinned
    comment or a sink -- what a caller records is the ledger entry's own state
    -- so a member renamed here is a refactor rather than a migration.
    """

    CREATED = "created"
    PRESENT = "present"
    PROVEN = "proven"
    MISMATCH = "mismatch"
    UNREADABLE = "unreadable"
    REFUSED = "refused"
    ABSENT = "absent"
    DELETED = "deleted"


# The two readings a reclamation may act on: the ref this generation
# preserved, and one already gone. Anything else is left exactly as it stands,
# mirror included.
_RECLAIMABLE = frozenset((
    SnapshotOutcome.PRESENT, SnapshotOutcome.ABSENT,
))


def create_snapshot_ref(
    spec: _config_models.RepoSpec, worktree: Path, *, ref: str, sha: str,
) -> SnapshotOutcome:
    """Preserve one exact commit under `ref`, or say why it was not.

    `PRESENT` is a first reading that already matched, and `CREATED` a push git
    accepted behind a reading that found no ref. Both are success, and `CREATED`
    does not prove this call wrote the ref: git also accepts the push where the
    same commit landed there in between.

    `MISMATCH` is never resolved here. A ref in this namespace is derived from
    one generation's identity, so another commit under it means either an
    identity two adjudications shared or somebody writing into the namespace by
    hand -- and both of those are questions for a human.
    """
    if not namespace.is_snapshot_ref(ref):
        log.error("refusing to create %r: not a snapshot ref", ref)
        return SnapshotOutcome.REFUSED
    observed = ref_transport._remote_ref_sha(spec, worktree, ref)
    if observed is None:
        return SnapshotOutcome.UNREADABLE
    if observed == sha:
        return SnapshotOutcome.PRESENT
    if observed:
        log.error(
            "%s already carries %s at %s, not the candidate %s it was to "
            "preserve; leaving it untouched",
            spec.slug, ref, observed, sha,
        )
        return SnapshotOutcome.MISMATCH
    created = ref_transport._push_ref(
        spec, worktree, ref=ref, revision=sha, expected=_ABSENT_LEASE,
    )
    return SnapshotOutcome.CREATED if created else SnapshotOutcome.REFUSED


def prove_snapshot_ref(
    spec: _config_models.RepoSpec, worktree: Path, *, ref: str, sha: str,
) -> SnapshotOutcome:
    """Fetch the snapshot back and prove it resolves here to `sha`.

    `REFUSED` is a ref outside the namespace or one that could not be fetched,
    and `MISMATCH` one that resolves here to anything but `sha`, or to nothing.
    """
    if not namespace.is_snapshot_ref(ref):
        log.error("refusing to fetch %r: not a snapshot ref", ref)
        return SnapshotOutcome.REFUSED
    mirror = _mirrors.local_snapshot_ref(spec, ref)
    # One lock over both, because the answer is about what THIS fetch brought:
    # another worktree of the same target root fetching the same ref between
    # them would have the resolution report on its landing rather than ours.
    with locks._target_root_lock(spec.target_root):
        fetched = branch_transport._authed_fetch(
            spec, f"+{ref}:{mirror}", cwd=worktree,
        )
        if fetched.returncode != 0:
            log.error(
                "%s: %s could not be fetched back after it was created: %s",
                spec.slug, ref, (fetched.stderr or "").strip(),
            )
            return SnapshotOutcome.REFUSED
        resolved = _mirrors._local_ref_sha(worktree, mirror)
    if resolved == sha:
        return SnapshotOutcome.PROVEN
    log.error(
        "%s: %s was fetched but resolves here to %r rather than to the "
        "candidate %s", spec.slug, ref, resolved, sha,
    )
    return SnapshotOutcome.MISMATCH


def delete_snapshot_ref(
    spec: _config_models.RepoSpec, worktree: Path, *, ref: str, sha: str,
) -> SnapshotOutcome:
    """Reclaim one snapshot ref, treating an absent one as already reclaimed.

    `ABSENT` is a success and is kept apart from `DELETED`, which is this
    call's own write. A ref carrying anything but `sha` is a `MISMATCH` and is
    left alone for a human; the read comes before the drop, so this host's copy
    is kept too.

    That copy goes before the remote ref does, and one that cannot be PROVEN
    gone is a `REFUSED` reclamation with the remote untouched. A remote already
    without the ref has the copy dropped all the same.
    """
    if not namespace.is_snapshot_ref(ref):
        log.error("refusing to delete %r: not a snapshot ref", ref)
        return SnapshotOutcome.REFUSED
    observed = observed_snapshot_ref(spec, worktree, ref=ref, sha=sha)
    if observed not in _RECLAIMABLE:
        return observed
    if not _mirrors._mirror_dropped(spec, worktree, ref):
        return SnapshotOutcome.REFUSED
    if observed == SnapshotOutcome.ABSENT:
        return observed
    return _taken_from_remote(spec, worktree, ref, sha)


def observed_snapshot_ref(
    spec: _config_models.RepoSpec, worktree: Path, *, ref: str, sha: str,
) -> SnapshotOutcome:
    """What the remote holds under one snapshot ref, writing nothing.

    The read half of the deletion. `PRESENT` is `sha` and nothing else: a ref
    carrying another commit is a `MISMATCH`, whether it is being read or
    reclaimed.
    """
    if not namespace.is_snapshot_ref(ref):
        log.error("refusing to ask about %r: not a snapshot ref", ref)
        return SnapshotOutcome.REFUSED
    observed = ref_transport._remote_ref_sha(spec, worktree, ref)
    if observed is None:
        return SnapshotOutcome.UNREADABLE
    if not observed:
        return SnapshotOutcome.ABSENT
    if observed != sha:
        log.error(
            "%s: %s carries %s rather than the candidate %s it preserved; "
            "leaving it untouched", spec.slug, ref, observed, sha,
        )
        return SnapshotOutcome.MISMATCH
    return SnapshotOutcome.PRESENT


def _taken_from_remote(
    spec: _config_models.RepoSpec, worktree: Path, ref: str, sha: str,
) -> SnapshotOutcome:
    """Ask the remote to let go of the one ref this generation preserved."""
    deleted = ref_transport._delete_remote_ref(
        spec, worktree, ref=ref, expected=sha,
    )
    return SnapshotOutcome.DELETED if deleted else SnapshotOutcome.REFUSED
