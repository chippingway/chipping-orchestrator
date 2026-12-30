# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Local snapshot mirrors, qualified by repository and read back at teardown.

Why reclamation proves a mirror absent before it deletes the remote ref, and
what a surviving one says, are in `docs/security.md#the-snapshot-ref-namespace`.
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import commands, locks
from orchestrator.git.snapshots import namespace
from orchestrator.git.worktrees import naming as _naming

log = logging.getLogger("orchestrator.git_plumbing")

# What separates a truncated repository segment from its digest, in the spelling
# the branch namespace already uses for its own lossy rewrites.
_DIGEST_MARK = "__h"


def local_snapshot_ref(spec: _config_models.RepoSpec, ref: str) -> str:
    """The local ref THIS repository's copy of one snapshot lands under.

    The child a split creates is told to read the snapshot out of this name, so
    the instruction and the fetch have to be one string.
    """
    return namespace.local_snapshot_ref(
        ref=ref, repository=_repository_segment(spec.slug),
    )


def local_snapshot_present(
    spec: _config_models.RepoSpec, worktree: Path, *, ref: str, sha: str,
) -> bool:
    """Whether this host still holds its copy of one snapshot, at `sha`.

    An identity check and not an existence one, since the agents' own worktrees
    share this ref store: yes only where `_local_ref_sha` answers `sha`. Every other
    commit, an empty `sha`, and an unreadable store all answer no.
    """
    if not sha:
        return False
    return _local_ref_sha(worktree, local_snapshot_ref(spec, ref)) == sha


def _repository_segment(slug: str) -> str:
    """The slug's branch-namespace segment, or past the bound a prefix of it plus the slug's digest.

    The digest is what keeps two long slugs sharing that prefix on two refs.
    """
    sanitized = _naming._sanitize_branch_segment(slug)
    if len(sanitized) <= namespace.MAX_REPOSITORY_SEGMENT:
        return sanitized
    digest = _naming._slug_digest(slug)
    kept = namespace.MAX_REPOSITORY_SEGMENT - len(digest) - len(_DIGEST_MARK)
    return _DIGEST_MARK.join((sanitized[:kept], digest))


def _mirror_dropped(
    spec: _config_models.RepoSpec, worktree: Path, ref: str,
) -> bool:
    """Take this host's copy of a snapshot down, and say whether it went.

    Answered by a READ rather than by an exit code: the delete runs against a
    ref store other worktrees of the same clone share, and a caller whose next
    step depends on the answer may not trust the return of the command that
    was supposed to produce it. A ref that was never fetched is already gone
    and answers yes without a complaint of its own.

    A mirror nothing deletes also holds the snapshot's objects against `gc` for
    as long as the clone lives.
    """
    mirror = local_snapshot_ref(spec, ref)
    with locks._target_root_lock(spec.target_root):
        dropped = commands._git_hardened(
            "update-ref", "-d", mirror, cwd=worktree,
        )
        gone = _local_ref_absent(worktree, mirror)
    if gone:
        return True
    log.error(
        "%s: local snapshot %s was not proven gone (%s); leaving %s on the "
        "remote rather than reclaiming it behind a copy that may outlive it",
        spec.slug, mirror, (dropped.stderr or "").strip(), ref,
    )
    return False


def _local_ref_absent(worktree: Path, ref: str) -> bool:
    """Whether git listed the ref store and named nothing at `ref`.

    An established absence rather than a resolution that failed, and the two
    are different answers however alike they look: `rev-parse` reports a ref
    that is not there, a git directory that has gone, and a store nothing can
    read with the same non-zero exit.

    `for-each-ref` separates the first from the second by exit code: it succeeds
    and names nothing when the store holds no such ref, and fails when there is
    no repository to read. A ref directory it may not open and a ref file that
    holds no object id it passes over on a zero exit, so either of those still
    reads as absent. What it printed is matched by name rather than
    counted, because a ref is also a prefix pattern -- what was asked about is
    this exact ref, and something nested under its name is not it.
    """
    listed = commands._git_hardened(
        "for-each-ref", "--format=%(refname)", "--end-of-options", ref,
        cwd=worktree,
    )
    if listed.returncode != 0:
        log.error(
            "could not read %s in %s: %s",
            ref, worktree, (listed.stderr or "").strip(),
        )
        return False
    return ref not in (listed.stdout or "").split()


def _local_ref_sha(worktree: Path, ref: str) -> str | None:
    """Resolve a fetched snapshot ref in this checkout, or None.

    Peeled to a commit so a ref somebody pointed at a tag object reads as the
    work rather than as the label on it.
    """
    resolved = commands._git_hardened(
        "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}",
        cwd=worktree,
    )
    named = (resolved.stdout or "").strip()
    if resolved.returncode != 0 or not named:
        return None
    return named
