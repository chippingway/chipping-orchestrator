# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether the pull request this issue records is already standing on the commit.

The window between a push that opened a pull request and a relabel that never
landed, read from the far end off `implementing_published_sha`, the receipt
this stage leaves naming the commit it pushed.

The receipt is proof of nothing by itself, and what makes it proof is asked of
the REMOTE: the pull request the receipt itself names, open, with its head in
this repository, standing on this exact commit, and open on the branch the seam
behind the answer would push. Every one of those is required and none of them
is widened. A proof that FAILS is a hold rather than a fall-through. Why the
note alone proves nothing, and what a call taken past a publication asks
instead, is in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`
("But the receipt is a local note").
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from orchestrator import config
from orchestrator.git.worktrees import naming as _naming
from orchestrator.typed_values import pinned_formats as _formats
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_overflow as _overflow,
    late_park_notices as _late_park_notices,
    late_publication_state as _late_publication_state,
    late_receipt_damage as _late_receipt_damage,
    late_records as _records,
)

log = logging.getLogger("orchestrator.workflow")


# Why the publication a receipt names could not be shown, spelled as the park
# comment reads it. Each is a different thing for an operator to reconcile.
_DAMAGED_RECEIPT = (
    "`{field}` is missing or is not a value this build can read"
)

_UNSCOPED_LEASE = (
    "the receipt names `{lease}` as the head its push replaced, and the call "
    "this candidate reached froze no publication for that to be about"
)

_UNREADABLE_PULL_REQUEST = (
    "pull request #{number} could not be read from this host"
)

_SETTLED_PULL_REQUEST = (
    "pull request #{number} is {state} rather than open"
)

_FOREIGN_REPOSITORY = (
    "pull request #{number} has its head in `{read}` rather than in "
    "`{expected}`, so it is not a publication this issue could have made"
)

_FOREIGN_BRANCH = (
    "pull request #{number} is open on `{read}` rather than on `{expected}`, "
    "which is the branch this publication would push"
)

_MOVED_HEAD = (
    "pull request #{number} stands at `{read}` rather than on that commit"
)


# What each refusal is logged and reported as. They are two different things
# for an operator to hold: one is a record the remote disagrees with, and the
# other is a record this build cannot read at all.
_UNPROVABLE_RECEIPT = "the publication its own receipt names cannot be shown"

_DAMAGED_GROUP = "the publication receipt group does not read back whole"


_UNPROVABLE_RECEIPT_PARK = (
    "{mentions} this issue's pinned comment records that this stage has "
    "already pushed, and this tick cannot show the publication that receipt "
    "is about: {refusal}. The candidate in the worktree is `{candidate}`. "
    "That note is never cleared, so measuring "
    "the commit again and publishing it would force-push a branch nothing "
    "here could confirm and open a second pull request over work the first "
    "may already carry. Nothing was pushed and nothing was discarded, and the "
    "receipt, the recorded pull request and whatever push is still owed are "
    "all left exactly as they stand. {remedy}"
)


_DAMAGED_RECEIPT_PARK = (
    "{mentions} this issue's pinned comment records that this stage has "
    "already pushed, and the receipt group that says so does not read back "
    "whole: {refusal}. The three members are one write -- the commit that "
    "reached the remote, the head it replaced, and the pull request it went "
    "onto -- so a group missing one of them, or carrying a value this build "
    "cannot read, is a record no tick here produced and nothing may act on. "
    "Nothing was measured, pushed or discarded, and the receipt, the recorded "
    "pull request and whatever push is still owed are all left exactly as "
    "they stand. {remedy}"
)


# What an operator does about it, which is not the same sentence for every
# refusal above. A publication nothing could SHOW is a disagreement between
# the record and the remote, and a fresh commit is a fresh question that this
# hold has nothing to say about -- the receipt names some other object id by
# then, so the road is not taken at all.
_MEASURED_AFRESH = (
    "Reconcile the pinned comment with what is on the remote, or commit again "
    "so the candidate is measured afresh."
)


# A receipt this build cannot READ is the opposite, and telling an operator to
# commit again would be advice that cannot work: the field is refused before
# any candidate is compared to it, so every later commit earns this same hold.
# The field itself is the only thing that ends it.
_REPAIR_THE_RECEIPT = (
    "Committing again will not clear this one: the group is read before any "
    "candidate is compared against it, so a fresh commit earns the same hold. "
    "Repair all three members in the pinned comment -- "
    "`implementing_published_sha`, the commit this stage last pushed, "
    "`implementing_published_lease`, the head that push replaced, and "
    "`implementing_published_pr`, the pull request it went onto -- or remove "
    "all three, if nothing was ever published from this branch, and the next "
    "tick reads the record again."
)


@dataclass(frozen=True)
class _Delivered:
    """The publication a receipt names, or the reason none could be shown.

    Both together because a caller needs both: the NUMBER is what the
    bookkeeping behind a proved publication is bound to, and the REFUSAL is
    what the park over an unprovable one has to tell a human -- a pull request
    somebody closed, one the branch moved off, and one open on another ref are
    three different things to reconcile.

    Empty on both counts for a call this question is not about at all: one
    that froze a publication of its own, and one whose receipt names some
    other commit.
    """

    number: int = 0
    refusal: str = ""

    @property
    def is_proved(self) -> bool:
        """Whether a pull request was shown standing on the commit."""
        return bool(self.number)


def _delivered_before_the_relabel(
    gate: _late_gate_models._Gate, candidate_sha: str,
) -> _Delivered:
    """The pull request already standing on this commit, or why none is.

    Taken ONCE per gate call and handed to each road that rests on it, rather
    than re-asked: a second reading is a second answer, and the roads it feeds
    have already decided to publish by the time one could disagree. It costs no
    request unless the receipt names the candidate in hand.

    Empty for a call that froze a publication, which has its own proof and
    spends no request on this one, and for a receipt naming some other commit
    -- neither is a question about the candidate in hand.

    A REFUSAL is the answer everywhere else the proof does not hold: a receipt
    scoped to a publication this call never froze, a pull request this host
    could not read, one that has merged or been closed, one in another
    repository, one standing on another commit, and one open on another
    branch. Each names itself, because what the caller does with one is park a
    human over it and they are different things to reconcile.

    A group this build cannot read WHOLE never reaches here, a receipt naming
    no pull request among them: `_holds_a_damaged_receipt` refuses both at the
    gate's own door, ahead of every road that could write over them, because
    the comparisons here cannot see one -- every late field is read
    fail-closed, so a hand edit comes back as no receipt at all.
    """
    if gate.entry is not None:
        return _Delivered()
    if _late_publication_state._published_commit(gate.state) != candidate_sha:
        return _Delivered()
    lease = _late_publication_state._published_lease(gate.state)
    if lease:
        return _Delivered(refusal=_UNSCOPED_LEASE.format(lease=lease))
    return _proved_against(
        gate, _late_publication_state._published_pull_request(gate.state), candidate_sha,
    )


def _proved_against(
    gate: _late_gate_models._Gate, number: int, candidate_sha: str,
) -> _Delivered:
    """Hold one numbered pull request to what the push behind it would do.

    Every term is compared against what the SEAM resolves rather than against
    anything the reading supplies for itself, since the question is whether its
    push would move anything: the repository it pushes to is this issue's own,
    the branch it would push is the one the record names, and the commit it
    would send is the candidate in hand.

    The REPOSITORY is asked first, because it is what makes the two below
    identify anything.
    """
    reading = _overflow._PublicationReading.taken(gate.gh, number)
    if reading.refusal is not None:
        return _Delivered(
            refusal=_UNREADABLE_PULL_REQUEST.format(number=number),
        )
    if reading.state != _overflow._OPEN:
        return _Delivered(refusal=_SETTLED_PULL_REQUEST.format(
            number=number, state=reading.state,
        ))
    if not gate.gh.is_own_repository(reading.head_repo):
        return _Delivered(refusal=_FOREIGN_REPOSITORY.format(
            number=number, read=reading.head_repo, expected=gate.gh.repo_slug,
        ))
    return _standing_where_the_push_lands(
        gate, reading, number, candidate_sha,
    )


def _standing_where_the_push_lands(
    gate: _late_gate_models._Gate,
    reading: _overflow._PublicationReading,
    number: int,
    candidate_sha: str,
) -> _Delivered:
    """Hold a live pull request of this repository's to the push's own terms.

    The two facts the SEAM decides rather than the remote: the branch it
    resolves from the record and pushes, and the commit it would send. Equal on
    both, the push has nothing left to do and the lookup behind it finds this
    very pull request; different on either, it would publish somewhere the
    proof was never taken.
    """
    branch = _naming._resolve_branch_name(
        gate.state, gate.spec, gate.issue.number,
    )
    if reading.head_branch != branch:
        return _Delivered(refusal=_FOREIGN_BRANCH.format(
            number=number, read=reading.head_branch, expected=branch,
        ))
    observed = _formats.as_hex(reading.head, _formats.COMMIT_LENGTHS)
    if observed != candidate_sha:
        return _Delivered(refusal=_MOVED_HEAD.format(
            number=number, read=observed or reading.head,
        ))
    log.info(
        "issue=#%d records pull request #%d already standing on %s; what is "
        "left for it is the bookkeeping behind a publication that happened",
        gate.issue.number, number, candidate_sha,
    )
    return _Delivered(number=number)


def _receipt_answers_alone(
    gate: _late_gate_models._Gate, delivered: _Delivered, candidate_sha: str,
) -> bool:
    """Whether a local receipt may vouch for this commit with nothing beside it.

    It never may, whatever the record beside it says.

    A call that DID freeze a publication asks the same question of what it
    FROZE rather than of the remote: the entry is a reading of the very pull
    request the record names, so a second one would only be a second chance to
    disagree with it. Both of its terms are required: the frozen head on the
    candidate, and the number the receipt names equal to the one it froze.

    A receipt naming NO pull request answers False there as it does at the
    other seam. There is no second place to look that is not a search, and a
    search by branch answers with whatever is open on the ref -- so the
    candidate goes back through the ordinary reading, which is the safe road:
    measured, then pushed leased against the head this call froze.
    """
    if gate.entry is None:
        return delivered.is_proved
    entry = gate.entry
    if entry.published_sha != candidate_sha:
        return False
    return bool(entry.pr_number) and (
        _late_publication_state._published_pull_request(gate.state) == entry.pr_number
    )


def _holds_a_damaged_receipt(gate: _late_gate_models._Gate) -> bool:
    """Park a record whose publication receipt group cannot be read whole.

    The park writes nothing else. The receipt, the recorded pull request, the
    approval and any debt beside them stand exactly as they were -- there for
    the terminal that drains finished work, and there for the retry once a
    human has repaired the group.

    Silent for every record that reads back whole, which is every ordinary
    tick, and for an issue that never published at all.
    """
    damaged = _late_receipt_damage._damaged_receipt(gate.state)
    if not damaged:
        return False
    refusal = _DAMAGED_RECEIPT.format(field=damaged)
    log.error(
        "issue=#%d carries a publication receipt group this build cannot "
        "read whole (%s); refusing to act on a record that claims a "
        "publication it cannot name",
        gate.issue.number, refusal,
    )
    return _late_park_notices._parked(
        gate,
        _records._reportable(
            gate, _late_state.read_late_generation(gate.state),
        ),
        _DAMAGED_GROUP,
        _DAMAGED_RECEIPT_PARK.format(
            mentions=config.HITL_MENTIONS,
            refusal=refusal,
            remedy=_REPAIR_THE_RECEIPT,
        ),
    )


def _holds_an_unprovable_receipt(
    gate: _late_gate_models._Gate, candidate_sha: str, delivered: _Delivered,
) -> bool:
    """Park a candidate whose own receipt names a publication nothing can show.

    Parked rather than held silently, because none of the refusals clears
    itself: a number the record never had, one this host cannot read, a pull
    request somebody settled, one in another repository, and one open
    somewhere else are each a disagreement between the pinned comment and the
    remote that a person resolves. The park writes nothing else -- the
    receipt, the recorded pull request, and any debt beside them stand exactly
    as they were, for the terminal that drains finished work or for the retry
    behind a repair.

    NOTHING is outside it, and an exemption or an approval naming the same
    commit least of all.

    Silent for every candidate no receipt names, which is every ordinary tick,
    and for a call that froze a publication of its own.
    """
    if not delivered.refusal:
        return False
    log.error(
        "issue=#%d records a receipt for %s and cannot show the publication "
        "it names (%s); refusing to measure and republish a commit this "
        "stage has already pushed",
        gate.issue.number, candidate_sha, delivered.refusal,
    )
    return _late_park_notices._parked(
        gate,
        _records._reportable(
            gate, _late_state.read_late_generation(gate.state),
        ),
        _UNPROVABLE_RECEIPT,
        _UNPROVABLE_RECEIPT_PARK.format(
            mentions=config.HITL_MENTIONS,
            candidate=candidate_sha,
            refusal=delivered.refusal,
            remedy=_MEASURED_AFRESH,
        ),
    )
