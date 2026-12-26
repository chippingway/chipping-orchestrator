# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether the size gate keeps a candidate off a pull request that is open.

The answer half of a gated publication, between the entry `late_overflow`
freezes and the push `late_push` makes with it. Everything the switch, the
record, and the measurement decide is asked here in one place.

What comes back is never a bare permission. A hold is the whole of what the
tick did -- parked, or handed to the adjudication -- and the caller pushes
nothing and hands the issue on to nothing. Anything else carries the two
commits the push has to be named and pinned by, plus the head the pull request
is standing on now, which is what says whether the push has anything left to
do at all.

Whether that publication has ENDED is this owner's too, and it is asked
immediately before the push rather than beside the answer above. The
protocol is in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, replace as _replace

from orchestrator import config
from orchestrator.git.measurement import commits as _measurement_commits
from orchestrator.workflow.late_split import (
    state as _late_state,
)
from orchestrator.workflow.stages.implementing import (
    late_approval_reading as _late_approval_reading,
    late_freeze as _freeze,
    late_gate as _gate,
    late_overflow as _overflow,
    late_park_notices as _late_park_notices,
    late_publication_state as _late_publication_state,
    late_records as _records,
    late_verdict_debt as _late_verdict_debt,
)
from orchestrator.workflow.stages.implementing.late_gate_models import (
    _Entered,
    _Gate,
    _GateVerdict,
    _PublicationEntry,
    _RecordedPublication,
)
from orchestrator.workflow.stages.implementing.state import _PR_NUMBER

log = logging.getLogger("orchestrator.workflow")


# The revision a checkout's own head is named by.
_HEAD = "HEAD"


# What the unpinnable-approval refusal is logged and reported as.
_UNPINNABLE_APPROVAL = "the approval records no head to pin its push against"


_UNPINNABLE_APPROVAL_PARK = (
    "{mentions} this issue owes a push for `{candidate}` -- a commit already "
    "adjudicated, so nothing measures it again -- and the pinned comment "
    "records no head to pin that push against. The lease is the whole of what "
    "stops it landing on a pull request somebody moved while the commit was "
    "waiting, so nothing was pushed. Repair the pinned comment, or commit "
    "again so the candidate is measured afresh."
)


@dataclass(frozen=True)
class _PublishedCandidate:
    """What the gate let through, and the two commits the push is named by.

    `revision` is the commit that was proved and measured, and it is what the
    push publishes. `lease` is the head the pull request was standing on when
    the entry was frozen, and it is what the push is pinned against.

    Where the switch kept the candidate out of the gate, the checkout names
    the commit and the lease is the caller's. `lease` is empty only for a caller
    that established none, and the push takes its own reading of the remote
    there. `revision` is empty only where the checkout could not name its own
    head at all.

    `standing` is the third: the head the pull request is on as this tick
    froze it, which is what says whether the push has anything left to do. It
    is the same value as `lease` wherever this tick took the reading, a
    different one for an approved commit -- whose lease is the head the
    reading was taken over rather than the head the remote is on now -- and
    empty where the switch kept the candidate out, since nothing read that
    pull request to say where it stands.

    `pull_request` is the fifth and is the only one the receipt behind the push
    can be bound by. The entry this call froze names it, and nothing past here
    can re-derive it: the gate's own subject is replaced locally to carry that
    entry, so the caller's copy never sees one. Zero where the switch kept the
    candidate
    out of the gate and the record names none either.

    `permitted_sha` is the fourth and is about the write PAST the push rather
    than the push itself: it is the commit a rewrite permit proved out for on
    this tick, and it is what licenses the receipt to carry a human's verdict
    over. Empty on every other road, the ordinary measurement's included --
    a permit that refused leaves the candidate to the cumulative gate, and a
    count the ceiling lets through publishes on that count and earns no
    exemption. Carried here rather than re-read from the comment, because a
    permission standing there says a permit was once granted and not that it
    still holds.

    `refused` says a `permit_only` caller's permit declined and nothing was
    measured in its place. It is a hold like any other here -- nothing is
    published -- and what makes it its own answer is that the gate took no
    park and made no route, so the caller is the one that has to fail closed.
    """

    held: bool
    revision: str = ""
    lease: str = ""
    standing: str = ""
    permitted_sha: str = ""
    pull_request: int = 0
    refused: bool = False


# What every held answer is, since a hold publishes nothing and so names
# neither commit.
_HELD = _PublishedCandidate(held=True)

# What a permit-only caller's refusal is: the same silence, handed back as the
# caller's own to answer for rather than as a tick the gate finished.
_REFUSED = _PublishedCandidate(held=True, refused=True)


def _holds_published_work(
    plain: _Gate, entered: _Entered,
) -> _PublishedCandidate:
    """Whether the size gate keeps this candidate off an open pull request."""
    recorded = _late_state.read_late_generation(plain.state)
    gate = _replace(
        plain,
        reconciling=entered.reconciling,
        answering=entered.answering,
        candidate=entered.candidate,
        spends=entered.spends,
        rewrite=entered.rewrite,
        permit_only=entered.permit_only,
    )
    if _freeze._outside_the_gate(gate, recorded):
        return _unentered(gate, _gate._holds_candidate(gate), entered)
    entry = _overflow._frozen_entry(gate, entered)
    if not entry.is_frozen:
        _overflow._refused_entry(gate, recorded, entry)
        return _HELD
    gate = _replace(gate, entry=entry)
    if _overflow._moved_publication(gate, recorded, entry):
        return _HELD
    return _measured(gate, _gate._holds_candidate(gate), entry)


def _unentered(
    gate: _Gate,
    verdict: _GateVerdict,
    entered: _Entered,
) -> _PublishedCandidate:
    """The answer for a candidate the switch kept out of the gate.

    A checkout that cannot name its own head leaves the answer empty, and the
    two steps behind it skip rather than compare against nothing: an unnamed
    push publishes whatever the branch has become, so there is no commit for
    either to be about.

    The debt this push owes is recorded against the caller's lease, and what
    it RESTS on is the verdict's own `basis` (`_GateVerdict` says why).
    """
    revision = verdict.candidate_sha or _checkout_head(gate)
    if not verdict.held:
        _late_verdict_debt._owed_by_an_unmeasured_push(
            gate, revision, entered.head, verdict.basis,
        )
    return _PublishedCandidate(
        held=verdict.held,
        revision=revision,
        lease=entered.head,
        permitted_sha=verdict.permitted_sha,
        refused=verdict.refused,
        # Nothing was frozen, so the publication this push goes onto is the one
        # the RECORD names. Unproven here and proved before it licenses
        # anything: what it buys is a receipt the next recovery can hold to a
        # number rather than one it would have to search a branch for.
        pull_request=_late_publication_state._recorded_pull_request(gate.state),
    )


def _publication_ended(gate: _Gate) -> bool:
    """Whether this publication ended while the tick was working up to it.

    A record that cannot name its pull request, one not read back open, and a
    close the latch observed each hold the tick -- nothing pushed,
    nothing relabelled, nothing announced -- and leave the record exactly as
    it stands for the cleanup it is owed.
    """
    number = _RecordedPublication.named_by(
        gate.state.get(_PR_NUMBER),
    ).number
    if not number:
        log.warning(
            "repo=%s issue=#%d is on a road that publishes onto a pull "
            "request the remote already carries and names none this build "
            "can read as one -- the field is absent, or is not an identity; "
            "refusing rather than pushing onto a publication nothing here "
            "can name",
            gate.spec.slug, gate.issue.number,
        )
        return True
    if not _overflow._PublicationReading.still_open(gate.gh, number):
        log.warning(
            "repo=%s issue=#%d records pull request #%d, which this host "
            "cannot read as open before the push; refusing rather than "
            "force-moving a branch whose pull request is over",
            gate.spec.slug, gate.issue.number, number,
        )
        return True
    if not gate.close_was_observed:
        return False
    log.warning(
        "repo=%s issue=#%d was observed closed before its branch was pushed; "
        "refusing the push rather than putting work on an issue nobody wants",
        gate.spec.slug, gate.issue.number,
    )
    return True


def _checkout_head(gate: _Gate) -> str:
    """The commit this checkout is standing on, or "" if it cannot say.

    Proved rather than read, for the reason every other commit in this domain
    is: a revision this host cannot peel is not an id anything downstream may
    be held to.
    """
    proved = _measurement_commits._prove_candidate_commit(gate.worktree, _HEAD)
    if proved.is_frozen:
        return proved.sha
    log.warning(
        "issue=#%d could not name the commit its checkout stands on; the "
        "push it is about goes out unnamed and unverified behind",
        gate.issue.number,
    )
    return ""


def _measured(
    gate: _Gate,
    verdict: _GateVerdict,
    entry: _PublicationEntry,
) -> _PublishedCandidate:
    """The answer for a candidate this call proved, measured, and let through.

    Which head the push is pinned to turns on whether this tick did the
    reading. Where it did, the entry it froze IS the reading, and it is what
    the push is pinned to. An APPROVED commit is pinned to its recorded lease
    and refused where that lease is gone, unless the pull request already
    stands on it and no push is left to pin.
    """
    if verdict.held:
        return _REFUSED if verdict.refused else _HELD
    standing = entry.published_sha
    if _late_approval_reading._approved_commit(gate.state) != verdict.candidate_sha:
        return _PublishedCandidate(
            held=False,
            revision=verdict.candidate_sha,
            lease=standing,
            standing=standing,
            permitted_sha=verdict.permitted_sha,
            pull_request=entry.pr_number,
        )
    lease = _late_approval_reading._approved_lease(gate.state)
    if not lease and standing != verdict.candidate_sha:
        return _unpinnable(gate, verdict.candidate_sha)
    return _PublishedCandidate(
        held=False,
        revision=verdict.candidate_sha,
        lease=lease or standing,
        standing=standing,
        permitted_sha=verdict.permitted_sha,
        pull_request=entry.pr_number,
    )


def _unpinnable(
    gate: _Gate, candidate_sha: str,
) -> _PublishedCandidate:
    """Refuse an approved commit whose lease the record cannot show."""
    log.error(
        "issue=#%d owes a push for approved commit %s and records no head to "
        "pin it against; refusing to publish onto a pull request nothing "
        "could be leased to",
        gate.issue.number, candidate_sha,
    )
    recorded = _late_state.read_late_generation(gate.state)
    _late_park_notices._parked(
        gate, _records._reportable(gate, recorded), _UNPINNABLE_APPROVAL,
        _UNPINNABLE_APPROVAL_PARK.format(
            mentions=config.HITL_MENTIONS, candidate=candidate_sha,
        ),
    )
    return _HELD
