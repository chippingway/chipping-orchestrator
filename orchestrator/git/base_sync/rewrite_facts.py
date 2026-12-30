# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Reading what a rebase left behind, and whether it still stands there.

Preparing a candidate is reading it, and each reading is asked
of the owner that already hardens that read -- the measurement's head proof,
the verification probes and status, the branch-geometry count, and the
authenticated branch read -- so none of them gains a second spelling here.

Why the same readings are taken again before a push is in
`docs/architecture.md#push-path-gitbranch_transport_push_branch`.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import branch_transport, ref_transport
from orchestrator.git.base_sync.rewrite_handoffs import (
    _BaseStanding,
    _CheckoutReading,
    _RewriteAttempt,
    _RewriteCandidate,
    _RewriteRefusal,
)
from orchestrator.git.measurement import commits as _measurement_commits
from orchestrator.git.publication import probes as _publication_probes
from orchestrator.git.verification import (
    probes as _verification_probes,
    status as _worktree_status,
)

# The checkout's own head, resolved and peeled by the proof the size gate
# reads it with.
_HEAD = "HEAD"


def _reads_the_checkout(
    spec: _config_models.RepoSpec, worktree: Path,
) -> _CheckoutReading:
    """Read the commit, tree, status, and base standing of one checkout.

    The tree and the base are asked of the proved id rather than of `HEAD`, for
    the reason `probes._tree_sha` gives. A head that could not be proved reads
    as "" and takes everything asked of it down with it, rather than letting git
    resolve an empty revision to whatever `HEAD` has become.
    """
    proved = _measurement_commits._prove_candidate_commit(worktree, _HEAD)
    head = proved.sha if proved.is_frozen else ""
    return _CheckoutReading(
        head=head,
        tree=_verification_probes._tree_sha(worktree, head),
        status=_worktree_status._worktree_status(worktree),
        base=_standing_on_the_base(spec, worktree, head),
    )


def _standing_on_the_base(
    spec: _config_models.RepoSpec, worktree: Path, head: str,
) -> _publication_probes._BranchDivergence:
    """Count `head` against the base ref the rebase replayed it onto.

    The local `<remote>/<base>` ref as it stands now; the tip it resolves to is
    what a later reading is compared with. A `head` of "" reads as unreadable.
    """
    if not head:
        return _publication_probes._BranchDivergence()
    return _publication_probes._branch_divergence(
        spec, worktree, spec.base_branch, head,
    )


def _standing_on_the_remote_base(
    spec: _config_models.RepoSpec, worktree: Path, candidate: _RewriteCandidate, onto: str,
) -> _BaseStanding:
    """Whether `candidate`'s head still stands on `onto`, the base tip its attempt recorded the replay made onto.

    What each answer means is `_BaseStanding`'s, and why the tip is proved by
    identity rather than off counts is in `docs/state-machine.md#pinned-state`
    ("Pinned state"). The count is taken afresh off the local base ref rather
    than off the reading the candidate was prepared with, since the ref lives
    in a store the worktree can write and may have moved since. Short of a count
    on another tip, which answers by itself, the remote is asked, without a
    fetch, whether its base is still there -- only it can say the base went
    elsewhere after the head was counted, while commands ran or a proof's
    requests were answered -- so the shared ref every other worktree counts from
    is left as it stands. A local count nobody could take still has the remote
    asked, and a remote base read elsewhere is movement then too; only both
    readings on `onto` stand. An attempt that recorded no tip proves nothing,
    and is answered first, with nothing read.
    """
    if not onto:
        return _BaseStanding.UNPROVEN
    counted = _standing_on_the_base(spec, worktree, candidate.rewritten_head)
    if counted.readable and counted.tip != onto:
        return _BaseStanding.MOVED if counted.behind else _BaseStanding.DROPPED
    remote = branch_transport._remote_branch_read(spec, worktree, spec.base_branch).sha
    if remote is not None and remote != onto:
        return _BaseStanding.MOVED
    if remote is None or not counted.readable:
        return _BaseStanding.UNREAD
    return _BaseStanding.STANDING


def _prepares_the_candidate(
    spec: _config_models.RepoSpec,
    worktree: Path,
    attempt: _RewriteAttempt,
    branch: str,
    remote: ref_transport._RefRead | None = None,
) -> _RewriteCandidate:
    """Read the candidate a finished rebase left in `worktree`.

    Read whole even where an early fact already refuses it, so the record
    says what every reading found rather than where this owner stopped
    looking.

    `remote` is what the caller already has for the branch, carried as handed in
    rather than read again, and not always a reading (`_RewriteCandidate`). Whatever
    the remote does after it is `rewrite_transport`'s to find, which reads the
    branch again before it pushes or observes.
    """
    return _RewriteCandidate(
        attempt=attempt,
        branch=branch,
        original_tree=_verification_probes._tree_sha(worktree, attempt.anchor),
        checkout=_reads_the_checkout(spec, worktree),
        remote=branch_transport._remote_branch_read(spec, worktree, branch) if remote is None else remote,
    )


def _rereads_the_candidate(
    spec: _config_models.RepoSpec,
    worktree: Path,
    candidate: _RewriteCandidate,
) -> _RewriteCandidate:
    """`candidate` with its checkout and its remote read again, as a push finds them.

    The attempt, the branch, and the original tree are the candidate's own and
    are carried over unread: the attempt is what was pinned before git ran, and
    the replaced commit's tree cannot change under its id.
    """
    return replace(
        candidate,
        checkout=_reads_the_checkout(spec, worktree),
        remote=branch_transport._remote_branch_read(spec, worktree, candidate.branch),
    )


def _moved_since(
    worktree: Path, candidate: _RewriteCandidate, now: _RewriteCandidate,
) -> _RewriteRefusal | None:
    """Why `now`, the candidate read again, may not be pushed, or None where it may.

    A checkout off the candidate's head is asked first, then what `now` itself refuses.
    Whether the base still carries its tip is asked last, and a remote already on the
    candidate does not excuse it: that is a claim of a landing, and a landing over a base that
    no longer carries the replay's tip is no publication to stand on either.
    """
    if now.rewritten_head != candidate.rewritten_head:
        return _RewriteRefusal.MOVED_CHECKOUT if now.rewritten_head else _RewriteRefusal.UNREADABLE_HEAD
    standing = now.refusal
    if standing not in {None, _RewriteRefusal.PUBLISHED}:
        return standing
    return _base_moved(worktree, candidate.checkout.base.tip, now.checkout.base.tip) or standing


def _base_moved(
    worktree: Path, observed: str, current: str,
) -> _RewriteRefusal | None:
    """Refuse a base ref not shown to carry the tip the candidate was read over.

    Reachability rather than equality, the rule the transfer permit holds a
    rewritten base to, because a base advances on its own: another fetch on
    the same clone moves the ref forward between the reading and the push,
    and the candidate is still a replay onto history the base carries. A tip
    the base no longer contains is a rewind or a repoint, and publishing over
    it would hand the pull request commits the base branch dropped. An ancestry
    git could not answer refuses the same way.
    """
    if current == observed:
        return None
    if _verification_probes._commit_contains(worktree, observed, current):
        return None
    return _RewriteRefusal.MOVED_BASE
