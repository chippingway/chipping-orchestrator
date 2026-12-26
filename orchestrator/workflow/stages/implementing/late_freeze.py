# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Prove the candidate and freeze or recover the exact base used for measurement.

A candidate must match the commit its caller named, and a reconciling tick
cannot adopt a checkout changed during its own work.
A retained base is recovered by object identity rather than replaced with
a fresh remote reading. The order and why each step holds are in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("The size gate a
committed candidate passes").
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.git.measurement import (
    commits as _measurement_commits,
)
from orchestrator.git.measurement.models import (
    FrozenCommit,
    MeasurementFailure,
)
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.implementing import (
    late_approval_reading as _late_approval_reading,
    late_freeze_guards as _late_freeze_guards,
    late_gate_models as _late_gate_models,
    late_measurement_state as _late_measurement_state,
    late_park_notices as _late_park_notices,
    late_park_state as _late_park_state,
    late_parks as _parks,
    late_records as _records,
)

log = logging.getLogger("orchestrator.workflow")

_HEAD = "HEAD"

def _candidate_commit(
    gate: _late_gate_models._Gate, recorded: LateGeneration,
) -> FrozenCommit | None:
    """The commit this tick decides about, or None when the gate is off for it.

    A caller that NAMED its candidate is proved even where the switch keeps it
    out, because the switch keeps candidates out of the MEASUREMENT and not
    out of a push that knows which commit it is sending. That proof is local
    -- a revision peeled in this checkout -- so an install with the gate off
    freezes no entry here, reads no pull request for the measurement, and
    parks over none; what it buys is the one comparison the naming exists
    for, and without it a commit landing between
    the caller's read and this one is published in its place.
    """
    if _outside_the_gate(gate, recorded) and not (gate.candidate or gate.captured):
        return None
    head = _measurement_commits._prove_candidate_commit(gate.worktree, _HEAD)
    if not recorded.candidate_sha:
        return head
    if head.is_frozen and head.sha == recorded.candidate_sha:
        return head
    return _reconciled_candidate(gate, recorded, head)


def _outside_the_gate(
    gate: _late_gate_models._Gate, recorded: LateGeneration,
) -> bool:
    """Whether the switch keeps this candidate out of the gate entirely.

    The one state `DECOMPOSE=off` answers outright, spelled once so every seam
    that measures asks it the same way -- and asks it before spending a read
    on anything the answer makes pointless. New work is all it decides: a
    record already in the gate, a call answering a reading the gate itself
    recorded, and a commit an approval still owes a push are each work the
    switch has nothing left to say about.

    A caller that may publish on a transfer permit and on nothing else is kept
    inside whatever the switch says.
    """
    if config.DECOMPOSE or recorded.candidate_sha or gate.permit_only:
        return False
    return not gate.answering and not _late_approval_reading._approved_commit(gate.state)


def _reconciled_candidate(
    gate: _late_gate_models._Gate, recorded: LateGeneration, head: FrozenCommit,
) -> FrozenCommit:
    """What a record whose candidate is not the current head is reconciled as.

    The recorded commit is proved FIRST, and a host that cannot peel it is
    refused. Past that proof a reconciliation refuses any other head without
    a name, readable or not, leaving the recorded pair for the retry, while an
    ordinary disposition hands the head back BY NAME as a fresh candidate.
    """
    kept = _measurement_commits._prove_candidate_commit(
        gate.worktree, recorded.candidate_sha,
    )
    if not kept.is_frozen:
        log.error(
            "issue=#%d records candidate %s, which this host cannot read; "
            "refusing to reconcile it against HEAD instead",
            gate.issue.number, recorded.candidate_sha,
        )
        return kept
    if gate.reconciling:
        log.error(
            "issue=#%d is reconciling recorded candidate %s and its checkout "
            "moved to %s mid-tick; refusing to read a head no run of this "
            "tick produced as fresh work",
            gate.issue.number, recorded.candidate_sha,
            head.sha or head.failure,
        )
        return FrozenCommit(
            failure=MeasurementFailure.CANDIDATE_UNREADABLE,
        )
    return head


def _frozen_pair(
    gate: _late_gate_models._Gate, recorded: LateGeneration, candidate_sha: str,
) -> LateGeneration | None:
    """Persist the exact pair a count is taken over, or park without one.

    A pair this issue already froze for the commit in hand is reused as it
    stands, and the remote is not asked again: its recorded base is proved.

    None is a base the remote would not name, or one this host does not hold,
    which is a measurement that did not happen. The identity is recorded all
    the same -- beside the failure, where the freeze puts it -- so the failure
    is reportable on both sinks and the retry has one exact object to ask for.

    A base that WAS frozen clears its misses in the same write that records the
    pair, since the write happens either way: what a retry is owed is the
    readings it has lost in a row, and one it did not lose is the end of that
    row.
    """
    if recorded.candidate_sha == candidate_sha:
        if recorded.base_sha:
            return _refrozen_base(gate, recorded)
        if _late_freeze_guards._damaged_unfrozen_record(gate, recorded):
            return None
    base = _measurement_commits._freeze_base_commit(gate.spec, gate.worktree)
    minted = _records._minted(gate, recorded, candidate_sha, base.sha)
    if not base.is_frozen:
        _parks._lost_reading(gate, minted, base.failure, base.detail)
        return None
    reached = _late_measurement_state._reached(minted)
    _late_park_state._persisted(gate, reached)
    return reached


def _refrozen_base(
    gate: _late_gate_models._Gate, recorded: LateGeneration,
) -> LateGeneration | None:
    """Prove the recorded pair may be reused here, or say why it may not.

    Whether the record may be ACTED on at all is asked first, and it is this
    owner's own precondition rather than each caller's, because the retry
    below is durable: it writes the miss it counted back onto the pinned
    comment. A record reaching that damaged -- or recorded against another
    issue -- would be rewritten under THIS issue's whole identity and become
    publishable the moment the base came back, which is a reading taken over
    there shipping work over here. A record nobody may act on is not a pair
    whose transport is worth retrying; it is one a human has to repair, and
    the roads in are too many for the proof to live on any of them.

    Past that proof the record is one the pinned comment may carry as it
    stands, so the retry persists it rather than an identity minted for the
    report: there is nothing left here to mint one for.
    """
    if _late_freeze_guards._damaged_record(gate, recorded):
        return None
    base = _measurement_commits._base_object_present(
        gate.spec, gate.worktree, recorded.base_sha,
    )
    if base.present:
        return _reached_base(gate, recorded)
    log.warning(
        "issue=#%d records base %s, which this host does not hold even after "
        "a fetch (%s); refusing to re-read the remote for a different one",
        gate.issue.number, recorded.base_sha, base.detail,
    )
    _parks._lost_reading(
        gate, recorded, MeasurementFailure.BASE_ABSENT, base.detail,
    )
    return None


def _reached_base(
    gate: _late_gate_models._Gate, recorded: LateGeneration,
) -> LateGeneration:
    """The record a base this host holds leaves, with any miss it owed dropped.

    Written where there is something to drop and only there. The reset has to
    be durable -- every tick is a fresh process, and the reading right after
    this one is the one a stale count would hand to a human early -- while a
    pair that never lost a reading would otherwise pay a pinned write on every
    tick for a field it does not carry.
    """
    reached = _late_measurement_state._reached(recorded)
    if reached == recorded:
        return recorded
    _late_park_state._persisted(gate, reached)
    return reached

# Why a candidate skips the measurement, spelled as the log line reads it.
# What a checkout standing somewhere other than the commit its caller named
# is reported and parked as.
_MOVED_OFF_THE_CALLER = (
    "the commit handed to it was `{named}` and its checkout stands on "
    "`{head}`"
)


_MOVED_OFF_THE_CALLER_PARK = (
    "{mentions} this stage read `{named}` as the commit it was about to "
    "publish, and the checkout it would publish from stands on `{head}`. "
    "Something committed over the worktree between the two readings, so the "
    "two are not one candidate -- measured and pushed as it stands, this "
    "issue would put `{head}` on the pull request while recording `{named}` "
    "as what it published. Nothing was pushed and nothing was recorded. "
    "Reconcile the worktree with what landed and the next tick reads it "
    "afresh."
)


def _moved_off_the_caller(
    gate: _late_gate_models._Gate, recorded: LateGeneration, candidate_sha: str,
) -> bool:
    """Refuse a checkout that is not the commit its caller named.

    Asked before anything is persisted or pushed. A report a captured
    completion handed off holds the checkout the same way, beside whatever
    the caller named (`_Gate.captured`).

    Silent where the caller genuinely read no commit -- a retry whose
    publication the approval on the record already identifies -- and where
    every commit named agrees with the head, which is every ordinary tick.
    """
    named = gate.moved_off(candidate_sha)
    if not named:
        return False
    log.error(
        "issue=#%d was handed %s to publish and its checkout stands on %s; "
        "refusing to measure a candidate its caller never read",
        gate.issue.number, named, candidate_sha,
    )
    return _late_park_notices._parked(
        gate, _records._named(gate, recorded, candidate_sha),
        _MOVED_OFF_THE_CALLER.format(
            named=named, head=candidate_sha,
        ),
        _MOVED_OFF_THE_CALLER_PARK.format(
            mentions=config.HITL_MENTIONS,
            named=named,
            head=candidate_sha,
        ),
    )
