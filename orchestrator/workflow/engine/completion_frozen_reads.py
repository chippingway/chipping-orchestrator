# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether a record a road's handoff froze still reads, for each one registered here (`READS`), told by its name.

A frozen record that moved is proved stale only where the record's own reader
takes its new spelling (`completion_prerequisites`); one no reader takes is
damage, and holds the capture. Each is read as its own owner reads it, absent
reading as gone and `null` as gone too, save in the records that take a `null`
as damage (the comment over `READS`). The settled report
or current evidence beside no handoff that describes it is damage too, and
the code-publication receipt's three members are read only as the one record they are
(`stages/implementing/late_receipt_damage`).

Which records each road freezes is "Pinned state" at
`docs/state-machine.md#pinned-state`.
"""
from __future__ import annotations

from functools import partial
from types import MappingProxyType

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    completion_frozen as _frozen,
    report_records as _report_records,
    report_settlement_state as _settlement,
    verification_record_state as _evidence_state,
    verification_records as _evidence_records,
    verification_settlement_state as _evidence_settlement,
)
from orchestrator.workflow.engine.delivery_fields import (
    PINNED_PR_LAST_REVIEW_COMMENT_ID,
    PINNED_PR_LAST_REVIEW_SUMMARY_ID,
)
from orchestrator.workflow.engine.report_consumed_values import consumable
from orchestrator.workflow.engine.report_replay_guards import companions_disagree
from orchestrator.workflow.engine.verification_current import handoff_describes
from orchestrator.workflow.stages.implementing import late_receipt_damage as _late_receipt_damage

_CURRENT_REPORT = _report_records.CURRENT_REPORT

_REPORT_HANDOFF = _report_records.REPORT_HANDOFF

_CURRENT_EVIDENCE = _evidence_records.CURRENT_EVIDENCE

_EVIDENCE_HISTORY = _evidence_records.EVIDENCE_HISTORY

_EVIDENCE_HANDOFF = _evidence_records.EVIDENCE_HANDOFF

_REVISION_FLOOR = _evidence_records.REVISION_FLOOR

# The id lists the in_review route bookmarks its batch under, one per id
# space, as `stages/fixing/bookmarks` spells them.
_BATCH_IDS = ("pending_fix_issue_ids", "pending_fix_review_ids", "pending_fix_review_summary_ids")

# The readers of the pull request's three surfaces.
_PR_READERS = (_pinned_keys.PR_LAST_COMMENT_ID, PINNED_PR_LAST_REVIEW_COMMENT_ID, PINNED_PR_LAST_REVIEW_SUMMARY_ID)

# The rounds a requirements-drift resume's outcome counts or resets.
_ROUNDS = (_pinned_keys.REVIEW_ROUND, _pinned_keys.CONFLICT_ROUND)

# The claims a requirements-drift resume is allowed on and settles beside its
# report: the report debt and the undescribed work it names, the fresh review
# budget an `in_review` hand-back reset, as `report_delivery` spells them, the
# drift the validating stage holds open across a park, and the round it stood
# down for.
_DRIFT_FLAGS = (
    "developer_report_owed",
    "developer_report_unreported_work",
    "developer_report_owed_round_reset",
    "requirements_drift_open",
    _pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND,
)

# What else the round `validating` stood down for may hold, as that stage
# spells it: a round a reply bought rather than an edit nobody delivered.
_BOUGHT_BY_A_REPLY = "bought_by_a_reply"


def settled_report_reads(state: PinnedState) -> bool:
    """Whether the settled report and its handoff read as the pair one settlement wrote, or as no settlement yet.

    Either one without the other, one spelled as nothing its reader takes --
    `null` included -- or a pair that contradicts itself
    (`report_replay_guards.companions_disagree`) is damage, never a report
    settled since.
    """
    if not _settlement.carries_settled_record(state):
        return True
    current = _settlement.read_current_report(state)
    handoff = _settlement.read_handoff(state)
    if current is None or handoff is None:
        return False
    return not companions_disagree(current, handoff)


def _settled_evidence_reads(state: PinnedState) -> bool:
    """Whether the current evidence and its handoff read as a settlement or an invalidation left them.

    An invalidation clears the current record alone, so a handoff that reads may
    stand without one. Current evidence has to read and match its handoff
    (`verification_current.handoff_describes`); anything else is damage.
    """
    if state.get(_CURRENT_EVIDENCE) is None:
        return not state.carries(_EVIDENCE_HANDOFF) or _evidence_settlement.read_evidence_handoff(state) is not None
    current = _evidence_settlement.read_current_evidence(state)
    return current is not None and handoff_describes(state, current)


def _batch_reads(field: str, state: PinnedState) -> bool:
    """Whether one bookmarked id list reads as its route writes it: whole ids, or cleared to `null`.

    The route writes each list of the ids it bookmarked and the round that
    closes it clears it to `null`, so either reads; anything else -- not a
    list, or a member that is no whole id, a `bool` included -- is damage
    (`stages/fixing/bookmarks._pending_fix_id_set` names no batch for it),
    never a batch bookmarked since.
    """
    recorded = state.get(field)
    if recorded is None:
        return True
    if not isinstance(recorded, list):
        return False
    return all(_pinned_values.whole_number(member) for member in recorded)


def _drift_reads(field: str, state: PinnedState) -> bool:
    """Whether one round or claim a drift resume froze reads as its writers leave it.

    A round is a whole count, never a `bool`, and a claim `true`, `false`, or
    cleared to `null` -- the round `validating` stood down for also the
    spelling of one a reply bought; unset reads as either's resting state.
    Anything else is damage, never a round counted or a claim taken since.
    """
    recorded = state.get(field)
    if recorded is None:
        return True
    if field in _ROUNDS:
        return _pinned_values.whole_number(recorded) and recorded >= 0
    bought = field == _pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND and recorded == _BOUGHT_BY_A_REPLY
    return bought or isinstance(recorded, bool)


def _reader_reads(field: str, state: PinnedState) -> bool:
    """Whether one pull request surface's reader reads as a watermark a settlement writes, or unset.

    Read as the report records read a consumed watermark
    (`report_consumed_values.consumable`). Unset is what an approval that could
    not read its pull request leaves, and anything else that reader refuses is
    damage.
    """
    recorded = state.get(field)
    return recorded is None or consumable([field, recorded])


# Each record's reader, by the record's name. The anchor, the in_review stamp,
# pending evidence, and current evidence are each cleared to `null`, so there
# it is a resting state and reads as gone. In the settled report pair, the
# evidence handoff, the evidence history, and the revision floor only a
# missing key reads as gone, and `null` is damage
# (`report_settlement_state.carries_settled_record`,
# `verification_settlement_state.read_evidence_history`,
# `verification_record_state._latest_revision`).
READS = MappingProxyType({
    _pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID: lambda state: (
        state.get(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID) is None
        or _pinned_values.as_recorded_number(state.get(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID)) is not None
    ),
    _pinned_keys.PENDING_FIX_AT: lambda state: isinstance(state.get(_pinned_keys.PENDING_FIX_AT), str | None),
    **dict.fromkeys(
        (_frozen.PUBLISHED_COMMIT, _frozen.PUBLISHED_LEASE, _frozen.PUBLISHED_PULL_REQUEST),
        lambda state: not _late_receipt_damage._damaged_receipt(state),
    ),
    **dict.fromkeys((_CURRENT_REPORT, _REPORT_HANDOFF), settled_report_reads),
    _pinned_keys.VERIFICATION_EVIDENCE_PENDING: lambda state: (
        state.get(_pinned_keys.VERIFICATION_EVIDENCE_PENDING) is None
        or _evidence_state.read_pending_evidence(state) is not None
    ),
    _EVIDENCE_HISTORY: lambda state: _evidence_settlement.read_evidence_history(state) is not None,
    **dict.fromkeys((_CURRENT_EVIDENCE, _EVIDENCE_HANDOFF), _settled_evidence_reads),
    _REVISION_FLOOR: lambda state: (
        not state.carries(_REVISION_FLOOR)
        or _pinned_values.as_recorded_number(state.get(_REVISION_FLOOR)) is not None
    ),
    **{field: partial(_batch_reads, field) for field in _BATCH_IDS},
    **{field: partial(_reader_reads, field) for field in _PR_READERS},
    **{field: partial(_drift_reads, field) for field in (*_ROUNDS, *_DRIFT_FLAGS)},
})


def evidence_unread(state: PinnedState) -> bool:
    """Whether the verification evidence a claim is judged over is claimed in a shape nobody can read.

    Any of its records spelled as nothing its reader takes, current evidence
    beside no handoff that describes it, or a latest revision nobody can say
    (`verification_record_state._latest_revision`) is damage: what a claim's
    standing reads as settled or lost over it is no proof either way.
    """
    damaged = not all(READS[field](state) for field in _evidence_records.EVIDENCE_RECORDS)
    return damaged or _evidence_state._latest_revision(state) is None
