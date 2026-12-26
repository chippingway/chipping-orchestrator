# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a reviewer round writes onto the pinned comment, and the room kept for it.

A round writes onto the comment the developer report it reviews settled on,
at three points. Before the spawn it writes the configured reviewer spec and
the subject the reviewer is handed (`_records_the_launch`), durably and ahead
of the launch, so a round that dies mid-review still says what it was shown.
At the launch the circuit writes the lifetime run charge, and as the reviewer
returns the tracked boundary accounts its usage in a commit of its own
(`usage_checkpoint`). On the return the round writes the session the reviewer
ran as, when it returned, and the subject it was handed, again, as the one a
reviewer really read (`_records_the_return`) -- and, where it approves, the
subject the approval covers in that same write. The writers here only stage;
the launch and the return land through guarded commits (`review_writes`).

A developer report is accepted only where the comment its settlement leaves
has room for every one of those (`reserves_the_round`). Otherwise a report
accepted at the ceiling is followed by a launch whose charge GitHub refuses on
every tick, or by an approval refused after the reviewer it cost has run. Each
is replayed through the writer that makes it, at the widest it can be written:
the subject at `ReviewSubject.widest`, the charge at the widest count this
domain records with a fingerprint as wide as the digest a launch is named by,
and the session at the width of the UUID every session id is read as. Each
REPLACES what stands under its key, so the widest of each bounds what any
number of later rounds leaves.

A Codex reviewer's launch is held to a narrower measurement of its own
(`beside_a_park`): the spec it records is the one configured when it
launches, so a report accepted under another leaves no promise about it. It
lands only where the comment has room beside it for the charge behind it and
for the park a reviewer its cybersecurity filter stopped takes, so that
reviewer is parked rather than spawned again by the next poll. No other
backend's reviewer is stopped so, and its launch is not held to this.

The usage accounting is no part of the round's writes, and is not reserved
here. Its counters are running totals every agent run on the issue adds to,
put down by the developer run whose report this is wherever its usage parsed,
and a run grows them by digits rather than by a record -- which no measurement
in this repository models for any run. So a stopped reviewer whose accounting
takes the last of the room its launch left is parked nowhere. The next
launch, measured over that accounting, is refused -- but one a shorter spec
makes room for spawns the flagged reviewer again without a continue.
"""
from __future__ import annotations

import copy
import hashlib
from uuid import UUID

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_values as _pinned_values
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
# read off its output, which is always a UUID -- and every UUID is spelled at
# this one width.
_WIDEST_SESSION_ID = str(UUID(int=0))


def _records_the_launch(
    state: PinnedState, subject: _review_subjects.ReviewSubject,
) -> None:
    """Stage the configured reviewer spec and the subject the reviewer is handed.

    The reviewer is spawned fresh every round with no resume, so both are
    overwritten every round, and a config flip mid-flight cannot rewrite
    which spec ran a round or what it was shown. The caller writes.
    """
    state.set(_REVIEW_AGENT, config.REVIEW_AGENT_SPEC)
    _review_subjects.record_reviewed(state, subject)


def _records_the_return(
    state: PinnedState,
    session_id: str | None,
    subject: _review_subjects.ReviewSubject,
) -> None:
    """Stage what a returned reviewer leaves: its session, when, and what it read.

    The subject is the one the launch wrote, recorded again because only this
    write says a reviewer was really handed it: the launch's own goes down
    before the run budget is asked, so a launch that budget refused leaves it
    beside a reviewer nobody invoked. A run that yielded no session id leaves
    the last one standing. Its usage is not staged: the tracked boundary
    accounted it as the reviewer returned. The caller writes.
    """
    if session_id:
        state.set(_LAST_REVIEW_SESSION_ID, session_id)
    state.set(_LAST_REVIEW_AT, _usage._now_iso())
    state.set(_review_subjects.RETURNED_SUBJECT, subject.recorded())


def reserves_the_round(state: PinnedState) -> None:
    """Stage every record a reviewer round writes, each at its widest.

    For a measurement, never for a write: `report_record_state` asks it of the
    comment a settlement would leave. The approval goes down without the
    stamps it retires, since the docs pass and the ready ping behind it write
    them back.
    """
    widest = _review_subjects.ReviewSubject.widest()
    _records_the_launch(state, widest)
    _reserves_the_run(state)
    state.set(_review_subjects.APPROVED_SUBJECT, widest.recorded())


def beside_a_park(state: PinnedState) -> PinnedState:
    """A copy of `state`, its launch staged, with its charge and a park of its return staged beside it at their widest.

    For a measurement, never for a write: `review_writes.lands_the_launch`
    asks it of the launch it is about to commit, with the notice such a park
    posts reserved by that measurement. The park is the widest a returned
    reviewer takes, a `reviewer_cyber_policy` one with its floor, and without
    the notice it owes, which it parks without where there is no room for it.
    Every field the return or the park may spell `null` is staged so, present
    or not: the notice owed, and the owed round and the requirements it was
    bought through, which the return discharges.
    """
    reserved = PinnedState(
        comment_id=state.comment_id,
        state_data=copy.deepcopy(state.state_data),
        parsed=state.parsed,
        supported=state.supported,
    )
    _reserves_the_run(reserved)
    reserved.set("awaiting_human", True)
    reserved.set(_state._PARK_REASON, _state._REASON_REVIEWER_CYBER_POLICY)
    reserved.set(_state._CYBER_POLICY_FLOOR, _pinned_values.MAX_RECORDED_NUMBER)
    for dropped in (_state._CYBER_POLICY_NOTICE, _state._REVIEWER_OWES_A_ROUND, _state._ROUND_BOUGHT_THROUGH):
        reserved.set(dropped, None)
    return reserved


def _reserves_the_run(state: PinnedState) -> None:
    """Stage the charge a launch is followed by and what its reviewer's return leaves, each at its widest."""
    # The charge adds one to the count it finds, so it is left one short of
    # the widest and charged through the ledger's own writer.
    state.set(
        _run_ledger_values.AGENT_RUNS_USED, _pinned_values.MAX_RECORDED_NUMBER - 1,
    )
    _run_ledger._reserve_run(state, _WIDEST_FINGERPRINT)
    _records_the_return(state, _WIDEST_SESSION_ID, _review_subjects.ReviewSubject.widest())
