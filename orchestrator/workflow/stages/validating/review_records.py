# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a reviewer round writes onto the pinned comment, and the room kept for it.

The writers here only stage; the launch and the return land through guarded
commits (`review_writes`).

A developer report is accepted only where the comment its settlement leaves
has room for the records `reserves_the_round` stages. Otherwise a report
accepted at the ceiling is followed by a launch whose charge GitHub refuses on
every tick, or by an approval refused after the reviewer it cost has run. Each
is staged at the widest it can be written, save the reviewer spec, staged as configured then, and
the session id, staged at a canonical UUID's width (`_WIDEST_SESSION_ID`), and REPLACES what stands
under its key, so they bound what any number of later rounds leaves under that spec and with session
ids no wider.

What a round writes, and what is left out of the reservation, are in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import hashlib
from uuid import UUID

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    review_subjects as _review_subjects,
    run_ledger as _run_ledger,
    run_ledger_values as _run_ledger_values,
    usage as _usage,
)
from orchestrator.workflow.stages.validating import state as _state

_REVIEW_AGENT = "review_agent"

_LAST_REVIEW_SESSION_ID = "last_review_session_id"

_LAST_REVIEW_AT = "last_review_at"

# A launch is charged under the SHA-256 hex digest of what it is, so this is as
# wide as any fingerprint the charge records.
_WIDEST_FINGERPRINT = "f" * len(hashlib.sha256().hexdigest())

# A reviewer never resumes, so the session id it is recorded with is the one
# read off its output, taken here to be a canonical UUID. That reading
# (`session_ids.parse_session_id`) also takes one ending in a newline, which is
# recorded wider than this.
_WIDEST_SESSION_ID = str(UUID(int=0))


def _records_the_launch(
    state: PinnedState, subject: _review_subjects.ReviewSubject,
) -> None:
    """Stage the configured reviewer spec and the subject the reviewer is handed; the caller writes."""
    state.set(_REVIEW_AGENT, config.REVIEW_AGENT_SPEC)
    _review_subjects.record_reviewed(state, subject)


def _records_the_return(
    state: PinnedState,
    session_id: str | None,
    subject: _review_subjects.ReviewSubject,
) -> None:
    """Stage what a returned reviewer leaves: its session, when, and what it read.

    A run that yielded no session id leaves the last one standing. The caller
    writes.
    """
    if session_id:
        state.set(_LAST_REVIEW_SESSION_ID, session_id)
    state.set(_LAST_REVIEW_AT, _usage._now_iso())
    state.set(_review_subjects.RETURNED_SUBJECT, subject.recorded())


def reserves_the_round(state: PinnedState) -> None:
    """Stage a round's launch, charge, return, and approved subject, each at the width this module reserves.

    For a measurement, never for a write. The approval is staged with the
    stamps it retires left standing, since the docs pass and the ready ping
    behind it write them back.
    """
    widest = _review_subjects.ReviewSubject.widest()
    _records_the_launch(state, widest)
    _reserves_the_run(state)
    state.set(_review_subjects.APPROVED_SUBJECT, widest.recorded())


def beside_a_park(state: PinnedState) -> PinnedState:
    """A copy of `state`, its launch staged, with its charge and a park of its return beside it as wide as reserved.

    For a measurement, never for a write; the notice such a park posts is that
    measurement's to reserve. The park is the widest a returned
    reviewer takes, a `reviewer_cyber_policy` one with its floor, and without
    the notice it owes, which it parks without where there is no room for it.
    Every field the return or the park may spell `null` is staged so, present
    or not: the notice owed, and the owed round and the requirements it was
    bought through, which the return discharges.
    """
    reserved = state.copied()
    _reserves_the_run(reserved)
    reserved.set(_pinned_keys.AWAITING_HUMAN, True)
    reserved.set(_pinned_keys.PARK_REASON, _state._REASON_REVIEWER_CYBER_POLICY)
    reserved.set(_state._CYBER_POLICY_FLOOR, _pinned_values.MAX_RECORDED_NUMBER)
    for dropped in (
        _state._CYBER_POLICY_NOTICE, _pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND, _state._ROUND_BOUGHT_THROUGH,
    ):
        reserved.set(dropped, None)
    return reserved


def _reserves_the_run(state: PinnedState) -> None:
    """Stage the charge behind a launch and what its reviewer's return leaves, each at the width reserved for it."""
    # The charge adds one to the count it finds, so it is left one short of
    # the widest and charged through the ledger's own writer.
    state.set(
        _run_ledger_values.AGENT_RUNS_USED, _pinned_values.MAX_RECORDED_NUMBER - 1,
    )
    _run_ledger._reserve_run(state, _WIDEST_FINGERPRINT)
    _records_the_return(state, _WIDEST_SESSION_ID, _review_subjects.ReviewSubject.widest())
