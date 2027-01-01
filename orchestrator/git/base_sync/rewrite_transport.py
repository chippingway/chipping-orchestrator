# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Publishing one exact rewrite candidate, and observing where it landed.

Every push here goes through the branch transport's hardened one; this owner
adds only the refusals `rewrite_facts` reads ahead of it and the reading that
classifies a push git did not confirm.

The refusals and the push are two calls (`_refused_before_the_push`,
`_pushes_the_candidate`), so a caller with a question of its own to ask
between them -- whether the publication ended while the remote was being read
-- asks it once the remote has been read and before anything is sent.

Nothing here decides what an outcome means for the issue. What refuses a push,
and what a lost answer comes to, is in
`docs/architecture.md#push-path-gitbranch_transport_push_branch`.
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import branch_transport, ref_transport
from orchestrator.git.base_sync import rewrite_facts as _rewrite_facts
from orchestrator.git.base_sync.rewrite_handoffs import (
    _LandedRewrite,
    _PushOutcome,
    _RewriteCandidate,
    _RewriteRefusal,
)

log = logging.getLogger("orchestrator.base_sync")

# The refusals a candidate's own readings may give that are read again before
# the push rather than answered off the preparation: none at all, and a remote
# already standing on the candidate, which is a landing only as of that reading.
_READ_AGAIN = frozenset((None, _RewriteRefusal.PUBLISHED))


def _refused_before_the_push(
    spec: _config_models.RepoSpec,
    worktree: Path,
    candidate: _RewriteCandidate,
) -> _LandedRewrite | None:
    """What `candidate` comes to with nothing sent, as the push would find it; None where it may go out.

    A refusal on the candidate's own readings is answered without touching
    git again, save the one that claims a landing (`_READ_AGAIN`). What the
    fresh reading refuses, and in what order, is `rewrite_facts._moved_since`'s.
    A remote that has left the candidate since it was read there is refused as
    moved where nothing else refuses first, back onto the anchor included, which
    is somebody's rollback rather than a branch to publish over.
    """
    prepared = candidate.refusal
    if prepared not in _READ_AGAIN:
        return _refused(candidate, candidate.remote, prepared)
    now = _rewrite_facts._rereads_the_candidate(spec, worktree, candidate)
    refusal = _rewrite_facts._moved_since(worktree, candidate, now)
    if prepared is not None:
        refusal = refusal or _RewriteRefusal.MOVED_REMOTE
    if refusal is None:
        return None
    return _refused(candidate, now.remote, refusal)


def _pushes_the_candidate(
    spec: _config_models.RepoSpec,
    worktree: Path,
    candidate: _RewriteCandidate,
) -> _LandedRewrite:
    """Push `candidate` leased to its original head, with no reading of its own ahead of it.

    For a caller that has just had `_refused_before_the_push` answer None.
    """
    accepted = branch_transport._push_branch(
        spec, worktree, candidate.branch,
        force_with_lease=candidate.original_head,
        revision=candidate.rewritten_head,
    )
    if accepted:
        return _LandedRewrite(
            candidate=candidate,
            outcome=_PushOutcome.ACCEPTED,
            remote=ref_transport._RefRead(sha=candidate.rewritten_head),
        )
    return _unconfirmed(spec, worktree, candidate)


def _proves_the_landing(
    spec: _config_models.RepoSpec,
    worktree: Path,
    candidate: _RewriteCandidate,
) -> _LandedRewrite:
    """Prove at the remote that the branch still stands on `candidate`, sending nothing.

    A push of the candidate leased to the candidate itself; why that proves the
    landing, and is never a push this tick made, is in the section the module
    docstring links. Proved, it is
    the publication refused as already published that it was.

    An answer git did not confirm is settled by reading the remote again, and
    a remote still on the candidate is that same refusal. A remote anywhere
    else is a rejection, and one nobody could read is uncertain, as a push's is.
    """
    rewritten = candidate.rewritten_head
    proved = branch_transport._push_branch(
        spec, worktree, candidate.branch,
        force_with_lease=rewritten,
        revision=rewritten,
    )
    standing = ref_transport._RefRead(sha=rewritten) if proved else branch_transport._remote_branch_read(
        spec, worktree, candidate.branch,
    )
    if standing.sha == rewritten:
        return _LandedRewrite(
            candidate=candidate,
            outcome=_PushOutcome.REFUSED,
            remote=standing,
            refusal=_RewriteRefusal.PUBLISHED,
        )
    log.warning(
        "PR #%d base rewrite %s on %s could not be proved standing; the remote now reads %s",
        candidate.attempt.pr_number, rewritten[:8], candidate.branch,
        standing.detail if standing.sha is None else standing.sha,
    )
    outcome = _PushOutcome.UNCERTAIN if standing.sha is None else _PushOutcome.REJECTED
    return _LandedRewrite(candidate=candidate, outcome=outcome, remote=standing)


def _refused(
    candidate: _RewriteCandidate,
    remote: ref_transport._RefRead,
    refusal: _RewriteRefusal,
) -> _LandedRewrite:
    """Record a publication a guard stopped, with nothing sent."""
    log.warning(
        "PR #%d base rewrite %s -> %s on %s not published: %s",
        candidate.attempt.pr_number, candidate.original_head[:8],
        candidate.rewritten_head[:8], candidate.branch, refusal,
    )
    return _LandedRewrite(
        candidate=candidate,
        outcome=_PushOutcome.REFUSED,
        remote=remote,
        refusal=refusal,
    )


def _unconfirmed(
    spec: _config_models.RepoSpec,
    worktree: Path,
    candidate: _RewriteCandidate,
) -> _LandedRewrite:
    """Classify a push that came back unconfirmed by reading the remote again (`_PushOutcome`)."""
    after = branch_transport._remote_branch_read(spec, worktree, candidate.branch)
    rejected = after.sha is not None and after.sha != candidate.rewritten_head
    outcome = _PushOutcome.REJECTED if rejected else _PushOutcome.UNCERTAIN
    log.warning(
        "PR #%d base rewrite push of %s onto %s leased to %s answered a "
        "failure; the remote now reads %s, so the push is %s",
        candidate.attempt.pr_number, candidate.rewritten_head[:8],
        candidate.branch, candidate.original_head[:8],
        after.detail if after.sha is None else after.sha, outcome,
    )
    return _LandedRewrite(candidate=candidate, outcome=outcome, remote=after)


def _observes_the_landing(
    spec: _config_models.RepoSpec,
    worktree: Path,
    candidate: _RewriteCandidate,
) -> _LandedRewrite:
    """Read where the remote has `candidate`'s branch now, pushing nothing.

    Read afresh rather than carried over from the one the candidate was prepared with, so
    a remote that moved past the recovery's own fetch is not called landed.
    """
    standing = branch_transport._remote_branch_read(
        spec, worktree, candidate.branch,
    )
    return _LandedRewrite(
        candidate=candidate, outcome=_PushOutcome.OBSERVED, remote=standing,
    )
