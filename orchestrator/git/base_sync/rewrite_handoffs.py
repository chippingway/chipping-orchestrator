# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The typed handoffs an automatic PR base rewrite crosses the git boundary as.

Frozen data and what follows from it, so whatever decides on a candidate or a landing
reads these records and owns its own writes. Who reads, pushes, and decides is in
`docs/architecture.md#push-path-gitbranch_transport_push_branch`.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from orchestrator.git.publication.probes import _BranchDivergence
from orchestrator.git.ref_transport import _RefRead
from orchestrator.git.verification.status import _WorktreeStatus
from orchestrator.workflow.state import WorkflowLabel


class _BaseStanding(StrEnum):
    """Whether a landed candidate's head still stands on the base tip its replay was made onto.

    STANDING is the base the head was counted against being that very tip,
    and the remote's base still on it. MOVED is a base gone elsewhere -- another
    counted base the head is behind, or a remote base read anywhere but on that
    tip -- which a later tick's fetch counts the head against again. DROPPED is
    a counted base that is some other commit the head is not behind -- rewound
    or repointed under it after the rebase -- so the head carries a base the
    branch no longer is. UNPROVEN is an attempt that recorded no tip to hold the
    base to, and UNREAD a reading that did not happen.
    """

    STANDING = "standing"
    MOVED = "moved"
    DROPPED = "dropped"
    UNPROVEN = "unproven"
    UNREAD = "unread"


class _RewriteRefusal(StrEnum):
    """Why a candidate may not be published, named rather than swallowed.

    Members are `StrEnum` so what a log line carries is the member itself.
    Unreadable and moved are kept apart, because the operator's next step
    differs: a reading that did not happen is a checkout or a transport to look
    at, while one that happened and disagrees is a write to account for. An
    ancestry git could not answer is the exception, and reads as a moved base
    (`rewrite_facts._base_moved`).
    """

    UNREADABLE_HEAD = "unreadable_head"
    UNMOVED = "unmoved"
    UNREADABLE_TREE = "unreadable_tree"
    DIRTY_TREE = "dirty_tree"
    UNREADABLE_BASE = "unreadable_base"
    UNREADABLE_REMOTE = "unreadable_remote"
    PUBLISHED = "published"
    MOVED_REMOTE = "moved_remote"
    MOVED_CHECKOUT = "moved_checkout"
    MOVED_BASE = "moved_base"


class _PushOutcome(StrEnum):
    """What one publication of a candidate came to, as far as anyone can say.

    `REFUSED` sent nothing: a guard stopped it first -- for a remote already
    on the candidate, one the caller may have proved still there
    (`rewrite_transport._proves_the_landing`). `ACCEPTED` is git
    answering that the branch is on the candidate. The other two are a push that
    came back unconfirmed, told apart by reading the remote again: `REJECTED`
    found the branch somewhere other than the candidate, and `UNCERTAIN` found
    it ON the candidate -- as an update that landed and whose answer was lost
    leaves it -- or could not read it at all. That last pair is one outcome
    because the response itself is what cannot be trusted; `landed` on the
    record says which of the two it was.

    `OBSERVED` is no push at all, for a rewrite an earlier tick may already have
    published: the remote read as it stands, save in the proof
    `_RewriteCandidate` names.
    """

    REFUSED = "refused"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    UNCERTAIN = "uncertain"
    OBSERVED = "observed"


@dataclass(frozen=True)
class _RewriteAttempt:
    """Which attempt a rewrite belongs to, in the terms it was started under.

    `anchor` is the head the checkout stood on before git ran: the commit
    the rewrite replaced, and the lease its publication is pinned to. The pull
    request and the stage are the publication the attempt was made for. A caller
    hands all three in rather than having them re-read off the issue.
    """

    anchor: str
    pr_number: int
    stage: WorkflowLabel | None


@dataclass(frozen=True)
class _CheckoutReading:
    """One reading of the checkout a rewrite stands in, taken together.

    `head` is the proved commit the checkout is on, save where `_RewriteCandidate`
    says it is substituted, and `tree` is the tree of the commit read, each ""
    where it could not be read. `status` is the hardened worktree
    status, unreadable kept apart from empty. `base` is the head's reading
    against `<remote>/<base>`: where it is `readable`, its tip is the commit that
    ref named and its `behind` how many commits of it the head read lacks.
    """

    head: str
    tree: str
    status: _WorktreeStatus
    base: _BranchDivergence


@dataclass(frozen=True)
class _RewriteCandidate:
    """What a rebase left behind, as the evidence its publication is decided on.

    `original_tree` is the tree of the head the rewrite replaced; the
    rewritten head and its tree are on `checkout`. `remote` is where the branch
    stood as the candidate was read: the remote's own answer, or the head a
    recovery's fetch found.

    The proof of a captured run ahead of a recovery park is the exception
    (`rewrite_landing_moved.proves_captured`). It takes the run's own head in place of
    the one read off the checkout, and needs no fetch, so `remote` may be "" for a
    branch nobody read. Neither is evidence of where anything stands: the proof reads
    both again (`rewrite_evidence_proof.last_word`).
    """

    attempt: _RewriteAttempt
    branch: str
    original_tree: str
    checkout: _CheckoutReading
    remote: _RefRead

    @property
    def original_head(self) -> str:
        """The head the rewrite replaced, which is also the publication's lease."""
        return self.attempt.anchor

    @property
    def rewritten_head(self) -> str:
        """The head `checkout` carries, which is the commit a publication names, or "" where none was proved."""
        return self.checkout.head

    @property
    def refusal(self) -> _RewriteRefusal | None:
        """The first reason this candidate may not be published, or None.

        In order: a head nobody can name, then a rebase that moved nothing -- which is no
        failure, only nothing to send -- then a tree that is not provably
        clean, and only then the base and the remote the push would go out
        over. A remote already on the candidate is refused as `PUBLISHED`, since
        it leaves nothing to publish; how that landing is proved to stand is
        `rewrite_transport._proves_the_landing`'s. Any other remote off the anchor
        is one the lease would reject, so it is refused before anything is sent.
        """
        remote = self.remote.sha
        refusals = (
            (not (self.original_head and self.rewritten_head), _RewriteRefusal.UNREADABLE_HEAD),
            (self.rewritten_head == self.original_head, _RewriteRefusal.UNMOVED),
            (not self._trees_read(), _RewriteRefusal.UNREADABLE_TREE),
            (bool(self.checkout.status.paths), _RewriteRefusal.DIRTY_TREE),
            (not self.checkout.base.readable, _RewriteRefusal.UNREADABLE_BASE),
            (remote is None, _RewriteRefusal.UNREADABLE_REMOTE),
            (remote == self.rewritten_head, _RewriteRefusal.PUBLISHED),
            (remote != self.original_head, _RewriteRefusal.MOVED_REMOTE),
        )
        return next((refusal for refused, refusal in refusals if refused), None)

    def _trees_read(self) -> bool:
        """Whether both tree identities and the status reading happened."""
        return bool(
            self.original_tree
            and self.checkout.tree
            and self.checkout.status.readable,
        )


@dataclass(frozen=True)
class _LandedRewrite:
    """What one publication of a candidate came to, beside the candidate itself.

    `remote` is the latest answer about the branch this record holds: what git
    said the leased update left it at, what a reading taken after a push git
    did not confirm found, what an observation found standing, or -- for a
    refusal, which sent nothing -- where the reading or proof behind it found the branch.
    The proof `_RewriteCandidate` names carries the candidate's own here.
    `refusal` names the guard that stopped a `REFUSED` publication.
    """

    candidate: _RewriteCandidate
    outcome: _PushOutcome
    remote: _RefRead
    refusal: _RewriteRefusal | None = None

    @property
    def landed(self) -> bool:
        """Whether the remote was shown standing on the candidate.

        False where that reading failed, too, and that is not a "no": nothing
        established where the branch is, and `remote` carries no `sha`.
        """
        rewritten = self.candidate.rewritten_head
        return bool(rewritten) and self.remote.sha == rewritten
