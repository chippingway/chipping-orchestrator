# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a pending capture's road still has to stand on, and whether its run's accounting read back.

A record saying a prerequisite is gone proves the capture stale; one claiming
it in a shape nobody can read holds the capture. A road that freezes a record
registers its reader here (`_READS`), with `completion_frozen_reads`, or with
the late-claims owner for a late one: nothing here can tell the move of an
unregistered record from its damage, so it holds the capture.

What each road stands on, and why an unfinished auto rebase or an unaccounted
run stops a handoff, is "The captured-completion recovery" at
`docs/state-machine.md#pinned-state`.

Only the record the dispatcher admitted is read, and nothing is written.
"""
from __future__ import annotations

import importlib
from types import MappingProxyType

from orchestrator.git.base_sync import state as _base_sync_state
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import (
    pinned_formats as _formats,
    pinned_keys as _pinned_keys,
    pinned_values as _pinned_values,
)
from orchestrator.workflow.engine import (
    completion_frozen as _frozen,
    completion_records as _records,
    completion_recovery_models as _models,
    completion_routes as _routes,
    report_rewrite_debt as _rewrite_debt,
    stage_targets as _stage_targets,
    usage_counters as _usage_counters,
    usage_receipts as _usage_receipts,
)
from orchestrator.workflow.engine.completion_frozen_reads import READS as _ROAD_READS
from orchestrator.workflow.engine.final_docs_records import read_final_docs
from orchestrator.workflow.late_split import keys as _late_keys, ledgers as _ledgers
from orchestrator.workflow.state import WorkflowLabel

# The owner of the returned reviewer verdict a change request is handed over,
# resolved when asked.
_VERDICTS_OWNER = _stage_targets._VALIDATING_REVIEW_VERDICTS_OWNER

# The anchor an auto rebase pins before git runs, spelled by the base sync.
_ANCHOR = _base_sync_state._PENDING_PUSH_SHA

# The stages only a pull request reaches, so a report under one is owed to the pull request the record names.
_PULL_REQUEST_STAGES = frozenset((
    WorkflowLabel.VALIDATING, WorkflowLabel.IN_REVIEW, WorkflowLabel.FIXING, WorkflowLabel.RESOLVING_CONFLICT,
))

_GONE = _models.Decision(_models.Standing.INVALID, _models.Reason.PREREQUISITE_GONE)

_UNREAD = _models.Decision(_models.Standing.UNCERTAIN, _models.Reason.PREREQUISITE_UNREAD)

# Whether a state's spelling of each frozen record no other table registers
# reads, by the record's name: absent or `null` reads as gone, and anything
# else has to be what the record's own reader takes -- a final docs pass's completion, which
# a rewritten-head refresh entered over that pass's lineage freezes, read
# whole. The stage owners among those readers are resolved when asked, the
# late records' by the late-claims owner's own table of the fields its claims
# judge (`late_claims._FIELD_READS`), asked beside these -- save the two a late
# revision's handoff freezes to say what its prompt quoted, and the three it
# freezes for the obligations a split took on, read here as the late record's
# own reader takes them: the late baseline's comment watermark, a whole id; the
# replies owed a whole quote and the split's children, each a list of whole
# ids; and the resource and consumer ledgers, each typed whole with nothing
# left verbatim -- any of them absent where the record carries none.
_READS = MappingProxyType({
    _rewrite_debt.REWRITE_DEBT: lambda state: (
        not _rewrite_debt.carries_rewrite_debt(state) or _rewrite_debt.read_rewrite_debt(state) is not None
    ),
    _pinned_keys.DOCS_FINAL_PROVENANCE: lambda state: (
        state.get(_pinned_keys.DOCS_FINAL_PROVENANCE) is None or read_final_docs(state) is not None
    ),
    _pinned_keys.PR_NUMBER: lambda state: (
        state.get(_pinned_keys.PR_NUMBER) is None or _rewrite_debt.pinned_pull_request(state) is not None
    ),
    _pinned_keys.REVIEW_RETURNED_VERDICT: lambda state: (
        state.get(_pinned_keys.REVIEW_RETURNED_VERDICT) is None
        or importlib.import_module(_VERDICTS_OWNER).ReturnedVerdict.read(
            state.get(_pinned_keys.REVIEW_RETURNED_VERDICT),
        ) is not None
    ),
    _late_keys.COMMENT_WATERMARK_ID: lambda state: (
        state.get(_late_keys.COMMENT_WATERMARK_ID) is None
        or _pinned_values.as_identity(state.get(_late_keys.COMMENT_WATERMARK_ID)) is not None
    ),
    _late_keys.OWED_REPLIES: lambda state: _ledgers.register_reads(
        state.get(_late_keys.OWED_REPLIES),
    ),
    _late_keys.SPLIT_CHILDREN: lambda state: _ledgers.register_reads(
        state.get(_late_keys.SPLIT_CHILDREN),
    ),
    _late_keys.RESOURCES: lambda state: not _ledgers.read_resources(
        state.get(_late_keys.RESOURCES),
    )[1],
    _late_keys.CONSUMERS: lambda state: not _ledgers.read_consumers(
        state.get(_late_keys.CONSUMERS),
    )[1],
})


def road_refusal(state: PinnedState, capture: _records.CompletionCapture) -> _models.Decision | None:
    """Why the records the road `capture` was taken on stands on refuse it, over `state`; or None."""
    for refusal in (_pull_request_refusal, _debt_refusal, _adjudication_refusal, _frozen_refusal):
        refused = refusal(state, capture)
        if refused is not None:
            return refused
    return None


def accounting_refusal(state: PinnedState, capture: _records.CompletionCapture) -> _models.Decision | None:
    """Why `capture`'s run's accounting has not read back over `state`, where it was captured unresolved; or None."""
    if capture.accounting is not _records.CaptureAccounting.UNRESOLVED:
        return None
    receipts = _usage_receipts.read(state)
    counted = receipts is not None and not _usage_counters.miscounted(state.state_data)
    if counted and receipts.covers(capture.invocation):
        return None
    return _models.Decision(_models.Standing.UNCERTAIN, _models.Reason.ACCOUNTING_UNRESOLVED)


def _pull_request_refusal(state: PinnedState, capture: _records.CompletionCapture) -> _models.Decision | None:
    """A record naming no pull request: gone under a pull-request stage; naming one nobody reads: held under any."""
    if state.get(_pinned_keys.PR_NUMBER) is None:
        return _GONE if capture.handoff.origin in _PULL_REQUEST_STAGES else None
    return _UNREAD if _rewrite_debt.pinned_pull_request(state) is None else None


def _debt_refusal(state: PinnedState, capture: _records.CompletionCapture) -> _models.Decision | None:
    """A rewritten-head refresh beside no debt, or another publication's, is gone; beside one nobody can read, held.

    The debt has to be the pinned pull request's, on the run's branch, and
    name as its rewritten head the commit the run reported on: a run asked
    for a report of that head and nothing else, which committed onto it or
    ended anywhere else, answers a debt nobody owes it.
    """
    if capture.handoff.route is not _routes.CompletionRoute.REPORT_REFRESH:
        return None
    if not _rewrite_debt.carries_rewrite_debt(state):
        return _GONE
    debt = _rewrite_debt.read_rewrite_debt(state)
    if debt is None:
        return _UNREAD
    pinned = (_rewrite_debt.pinned_pull_request(state), capture.run.branch, capture.run.source_sha)
    return None if (debt.pr_number, debt.branch, debt.rewritten_head) == pinned else _GONE


def anchor_refusal(state: PinnedState) -> _models.Decision | None:
    """Why an auto-rebase attempt recorded over the capture's branch, and not yet ended, refuses it; or None.

    An anchor that reads as a commit answers INVALID. It is pinned before git
    runs, so it says an attempt began, not that the branch was rewritten; what
    the answer comes to is `completion_recovery._invalidates`'s. Only an absent
    or null field is no anchor, since every step that ends an attempt blanks it
    to null (`git/base_sync/attempts._clears_the_attempt`): any other spelling --
    `false` or an empty string among them -- is a claim nobody can read, and
    answers UNCERTAIN.
    """
    anchor = state.get(_ANCHOR)
    if anchor is None:
        return None
    if _formats.as_hex(anchor, _formats.COMMIT_LENGTHS) is None:
        return _models.Decision(_models.Standing.UNCERTAIN, _models.Reason.ANCHOR_UNREAD)
    return _models.Decision(_models.Standing.INVALID, _models.Reason.ANCHORED)


def _adjudication_refusal(state: PinnedState, capture: _records.CompletionCapture) -> _models.Decision | None:
    """A late revision beside a late record nobody can read: held; beside no live adjudication: gone.

    The damage is asked first, since it can read as no live adjudication too.
    """
    if capture.handoff.route is not _routes.CompletionRoute.LATE_REVISION:
        return None
    if importlib.import_module(_stage_targets._LATE_CLAIMS_OWNER)._claims_a_reading(state):
        return _UNREAD
    late_relabel = importlib.import_module(_stage_targets._LATE_RELABEL_OWNER)
    return None if late_relabel._adjudicating(state) else _GONE


def _frozen_refusal(state: PinnedState, capture: _records.CompletionCapture) -> _models.Decision | None:
    """A record the road's handoff was frozen over, moved since: proved stale where its reader reads it, held where not.

    A moved record no reader is registered for holds too.
    """
    moved = _frozen.moved_since(state, capture.handoff.frozen)
    if not moved:
        return None
    reads = {**importlib.import_module(_stage_targets._LATE_CLAIMS_OWNER)._FIELD_READS, **_ROAD_READS, **_READS}
    for field in moved:
        reader = reads.get(field)
        if reader is None or not reader(state):
            return _UNREAD
    return _models.Decision(_models.Standing.INVALID, _models.Reason.HANDOFF_MOVED)
