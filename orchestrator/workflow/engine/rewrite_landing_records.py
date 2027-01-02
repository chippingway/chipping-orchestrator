# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the evidence records say a finish of a landed base rewrite already did for the head it published.

A finish records evidence for a head only once it has seen the push of that
head land: a pending transaction, current evidence it settled, a history
entry it retired, or a failed run's notice (`rewrite_finish_failures`). It
resolves that evidence before it announces the head, so a tick lost in
between leaves those records with no announcement mark beside them, and they
still say the push landed.

The evidence history keeps only its latest entries, so records another road
writes can push a retired run out of it; the receipt the finish puts on the
attempt (`records`, `pending_auto_base_rebase_evidence_receipt`) outlives that,
and is also what says whose a pending transaction is (`captured`). How the
recovery and the finish act on these answers is in
`docs/state-machine.md#pinned-state` ("The verification-evidence transaction").
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.auto_rebase import attempt_records as _attempt_records, state as _base_sync_state
from orchestrator.workflow.engine import (
    rewrite_finish_failures as _failures,
    verification_record_state as _record_state,
    verification_settlement_state as _settlement,
)
from orchestrator.workflow.engine.verification_records import CurrentEvidence, PendingEvidence


def saw_land(state: PinnedState, head: str) -> bool:
    """Whether a finish recorded evidence for `head`, which it does only once it saw that push land.

    An evidence record naming `head` says so, and so does the attempt's receipt
    beside its record of `head` as the replay.
    """
    if not head:
        return False
    pending = _record_state.read_pending_evidence(state)
    named = pending is not None and pending.binding.target.target_head == head
    named = named or _receipted(state, head)
    return named or resolved(state, head) or _failures.recorded(state, head) is not None


def resolved(state: PinnedState, head: str) -> bool:
    """Whether evidence for `head` was already settled or retired on `state`: current, or in the history."""
    settled = (_settlement.read_current_evidence(state), *(_settlement.read_evidence_history(state) or ()))
    heads = (record.binding.target.target_head for record in settled if record is not None)
    return head in heads


def out_of_step(state: PinnedState, current: CurrentEvidence | None) -> str:
    """Why a record beside evidence a finish of the attempt already resolved holds its route over `current`, or "".

    Any pending record, and -- beside `current`, the evidence current for the
    head, where there is one -- a handoff that does not name it, a revision
    floor nobody can read, or a revision spent past it. Nobody can say what
    was owed beside any of them.
    """
    if _record_state.carries_pending_evidence(state):
        return "a pending record no finish of this landing can answer stands beside it"
    if current is None:
        return ""
    handoff = _settlement.read_evidence_handoff(state)
    named = None if handoff is None else (handoff.receipt, handoff.revision)
    spent = _record_state._latest_revision(state)
    return next((why for refused, why in (
        (named != (current.receipt, current.revision), "the evidence handoff does not name it"),
        (spent is None, "nobody can say which revision was spent last"),
        (spent != current.revision, "a revision past it was spent"),
    ) if refused), "")


def capture_answered(state: PinnedState) -> bool:
    """Whether the transaction a finish of the attempt recorded was settled or retired since, history kept or not.

    Read off the receipt the finish put on the attempt (`records`), which
    outlives the evidence history: one naming no pending transaction -- the
    pending record another, unreadable, or gone -- is a capture this landing
    already answered, however many records another road wrote past it since.
    """
    receipt = state.get(_base_sync_state._PENDING_EVIDENCE_RECEIPT)
    if receipt is None:
        return False
    pending = _record_state.read_pending_evidence(state)
    return pending is None or pending.receipt != receipt


def records(staged: PinnedState, pending: PendingEvidence) -> bool:
    """Stage `pending` with the attempt's receipt of it, measured together; whether both were staged.

    One write carries both, so the transaction and the word that it is the
    finish's land together or not at all. A refusal leaves `staged` exactly as
    it was.
    """
    kept = dict(staged.state_data)
    staged.set(_base_sync_state._PENDING_EVIDENCE_RECEIPT, pending.receipt)
    if _record_state.record_pending_evidence(staged, pending):
        return True
    staged.state_data = kept
    return False


def captured(state: PinnedState) -> PendingEvidence | None:
    """The pending transaction a finish of the attempt recorded, which `state` still carries; or None.

    The one under the attempt's receipt, whatever head it names; with no
    receipt on the attempt, one about the head its announcement mark names.
    """
    pending = _record_state.read_pending_evidence(state)
    if pending is None:
        return None
    receipt = state.get(_base_sync_state._PENDING_EVIDENCE_RECEIPT)
    if receipt is None:
        owned = pending.binding.target.target_head == state.get(_base_sync_state._PENDING_ANNOUNCED_SHA)
    else:
        owned = receipt == pending.receipt
    return pending if owned else None


def _receipted(state: PinnedState, head: str) -> bool:
    """Whether the attempt carries a finish's receipt and its record names `head` as the replay that finish landed."""
    receipt = state.get(_base_sync_state._PENDING_EVIDENCE_RECEIPT)
    return receipt is not None and _attempt_records._pending_rewrite(state).names(head)
