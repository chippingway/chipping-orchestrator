# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The guarded commits a landed base rewrite's finish writes through, and the park it takes for want of room.

Each lands through the tick-state guard the developer report's commits use
(`report_commits.ReportCommit`), decided on the records it declares and on the
pinned fields the publication is resolved from (`ReportWrite.on_the_publication`).
What a write has to land exactly is among the records it is decided on too, for
the reason `pinned_commit` gives.

A write refused or never confirmed stops the route there (`lands`, `prepares`):
a refusal writes nothing, and an edit GitHub never confirmed may or may not
have landed. What each write makes durable is in
`docs/state-machine.md#base-refresh` ("The base-rewrite finalization contract",
under **Durable checkpoints**).
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from types import MappingProxyType

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import attempts as _attempts, state as _base_sync_state
from orchestrator.workflow.engine import (
    guards as _guards,
    pinned_commit_models as _commit_models,
    report_commits as _commits,
    report_rewrite_debt as _rewrite_debt,
    rewrite_finish_debt as _debt,
    rewrite_finish_failures as _failures,
    verification_durable as _durable,
    verification_records as _evidence_records,
)
from orchestrator.workflow.engine.report_evidence_models import ReportEvidence, ReportEvidenceVerdict
from orchestrator.workflow.engine.rewrite_finish_models import FinishOutcome, LandedFinish
from orchestrator.workflow.engine.verification_carries import ABANDONS
from orchestrator.workflow.engine.verification_proof import ProofReading

log = logging.getLogger("orchestrator.workflow")

_ATTEMPT = frozenset(_attempts._ATTEMPT_KEYS)

_PARK_FLAGS = frozenset((_pinned_keys.AWAITING_HUMAN, _pinned_keys.PARK_REASON))

# The reason a debt with no room is parked under.
_FOR_THE_DEBT = _base_sync_state._REASON_AUTO_BASE_REBASE_UNRECORDED_DEBT

# The records a rewrite's debt is staged over: the report records whose settled
# subject it follows, and the claim already standing.
_CLAIM = frozenset((*_commits.REPORT_RECORDS, _rewrite_debt.REWRITE_DEBT))

# The evidence records a landed head's evidence step resolves before the
# announcement: one that reads otherwise than the step left it is evidence the
# announcement would otherwise go out over unresolved.
_EVIDENCE_RECORDS = frozenset(_evidence_records.EVIDENCE_RECORDS)

CHECKPOINT = _commits.ReportWrite(
    owned=frozenset((
        _rewrite_debt.REWRITE_DEBT,
        _pinned_keys.REVIEW_ROUND,
        _base_sync_state._PENDING_ANNOUNCED_SHA,
        _base_sync_state._PENDING_ANNOUNCED_EVENT,
    )),
    decided_on=_CLAIM | _ATTEMPT | _PARK_FLAGS | {_pinned_keys.REVIEW_ROUND} | _EVIDENCE_RECORDS,
)

EVIDENCE = _commits.ReportWrite(
    owned=frozenset((
        _pinned_keys.VERIFICATION_EVIDENCE_PENDING,
        _evidence_records.CURRENT_EVIDENCE,
        _evidence_records.EVIDENCE_HISTORY,
        _evidence_records.REVISION_FLOOR,
        _failures.FAILED_VERIFICATION,
        _base_sync_state._PENDING_EVIDENCE_RECEIPT,
    )),
    decided_on=frozenset(_durable._BOUND_RECORDS) | _ATTEMPT | {_rewrite_debt.REWRITE_DEBT},
)

# An abandonment staged on the tick's own copy: decided on the records it
# retires and the attempt, so a review or report record it never reads is kept
# as the comment carries it -- save a carry's approval the copy still names,
# which a comment carrying another refuses as the conflict it is.
ABANDONMENT = _commits.ReportWrite(
    owned=frozenset((*ABANDONS, _base_sync_state._PENDING_REWRITE_BASE)),
    decided_on=frozenset((_pinned_keys.VERIFICATION_EVIDENCE_PENDING, _evidence_records.EVIDENCE_HISTORY)) | _ATTEMPT,
)

# Decided on the attempt, so the record lands only where the attempt still
# reads as the tick read it.
ANNOUNCED_EVENT = _commits.ReportWrite(
    owned=frozenset((_base_sync_state._PENDING_ANNOUNCED_EVENT,)),
    decided_on=_ATTEMPT,
)

FINISH = _commits.ReportWrite(
    owned=_ATTEMPT | _PARK_FLAGS | {
        _pinned_keys.REVIEW_ROUND, _pinned_keys.LAST_ACTION_COMMENT_ID, _failures.FAILED_VERIFICATION,
    },
    decided_on=_ATTEMPT | _PARK_FLAGS | {
        *_durable._BOUND_RECORDS, _pinned_keys.REVIEW_ROUND, _rewrite_debt.REWRITE_DEBT,
    },
)

# Decided on the round too: how wide it is decides which of the two writes the
# debt was measured on had no room.
PARK = _commits.ReportWrite(
    owned=_PARK_FLAGS | {_pinned_keys.LAST_ACTION_COMMENT_ID},
    decided_on=_CLAIM | _ATTEMPT | _PARK_FLAGS | {_pinned_keys.REVIEW_ROUND},
)

# The records a transaction recorded for the landed head is bound through.
_BOUND = frozenset(_durable._BOUND_RECORDS)

# What a refusal that read a record of `_BOUND` moved observed: movement under
# any transaction recorded for the head, which the caller hands to the last
# word as its proof, so a record put back before that word reads it again
# revives nothing (`rewrite_finish_captured.stands_before_the_route`).
_BOUND_MOVED = ReportEvidence(
    ReportEvidenceVerdict.DEFER, "a record the evidence is bound through moved under a write finishing the landing",
)

# What a write refused, or sent and never confirmed, is answered as.
_UNLANDED = MappingProxyType({
    _commit_models.CommitStatus.UNCONFIRMED: FinishOutcome.UNCONFIRMED,
    _commit_models.CommitStatus.REFUSED: FinishOutcome.REFUSED,
})


def staging(finish: LandedFinish) -> PinnedState:
    """A copy of the tick's state for one write to be staged on, the tick's own left as it is."""
    return _commits.ReportCommit(finish.gh, finish.issue, finish.state).staging()


def retirement(finish: LandedFinish) -> PinnedState:
    """The tick's state with the `FINISH` write staged on a copy of it.

    The whole attempt retired, the round reset, and the human reply a recovery
    re-entered on spent with the park it answered: a finish that dropped the
    attempt without spending that reply would leave the park flagged beside a
    route nothing brings back. A failure notice recorded for any head is
    cleared with it: the pull request carries the landed head's before its
    route is taken, a head continued to another rebase owes none, and one about
    another head is no record of this landing's.
    """
    staged = staging(finish)
    if finish.retry is not None:
        staged.set(_pinned_keys.LAST_ACTION_COMMENT_ID, finish.retry)
        staged.clear_park()
    _attempts._clears_the_attempt(staged)
    staged.set(_pinned_keys.REVIEW_ROUND, 0)
    if staged.carries(_failures.FAILED_VERIFICATION):
        staged.set(_failures.FAILED_VERIFICATION, None)
    return staged


def prepares(
    finish: LandedFinish,
    staged: PinnedState,
    write: _commits.ReportWrite,
    **reserves: bool,
) -> FinishOutcome | None:
    """None where `staged` would land as `write` now, measured over the fresh comment; REFUSED otherwise.

    What a write is prepared ahead of, and what `reserves` holds room for, are
    `report_commits.ReportCommit.prepares`'s to say.
    """
    commit = _commits.ReportCommit(finish.gh, finish.issue, finish.state)
    return _stopped(finish, commit.prepares(staged, write.on_the_publication(), **reserves))


def lands(
    finish: LandedFinish,
    staged: PinnedState,
    write: _commits.ReportWrite,
    observed: ProofReading | None = None,
) -> FinishOutcome | None:
    """Land `staged` as `write` over the fresh comment: None where it landed, laid over the tick's state.

    REFUSED where it was refused with nothing written, and UNCONFIRMED where it
    went out and nothing confirmed it. `observed` collects the movement a
    refusal read (`_stopped`).
    """
    commit = _commits.ReportCommit(finish.gh, finish.issue, finish.state)
    return _stopped(finish, commit.lands(staged, write.on_the_publication()), observed)


def abandons(finish: LandedFinish, stage: Callable[[PinnedState], bool]) -> bool | None:
    """Stage an abandonment on a copy of the tick's state with `stage`, and land it as `ABANDONMENT`.

    Whether what `stage` staged fit -- the transaction retired into history,
    or only dropped -- or None where the write was refused or never
    confirmed.
    """
    staged = staging(finish)
    fits = stage(staged)
    return fits if lands(finish, staged, ABANDONMENT) is None else None


def parks(finish: LandedFinish) -> FinishOutcome:
    """Park `finish`'s landing for want of room for its debt: prepared, then its notice posted, then landed.

    Nothing is reset and nothing is cleared: the pull request already carries
    the head, and the attempt is what the reply brings back to record the debt
    and finish the route once somebody has made room. A park `prepares`
    refuses posts nothing; one refused or never confirmed at the write behind
    the notice (`lands`) leaves the notice on the thread.
    """
    staged = staging(finish)
    staged.set(_pinned_keys.AWAITING_HUMAN, True)
    staged.set(_pinned_keys.PARK_REASON, _FOR_THE_DEBT)
    stopped = prepares(finish, staged, PARK, notice=True)
    if stopped is not None:
        return stopped
    message = _debt.unrecorded(finish)
    _guards._park_awaiting_human(finish.gh, finish.issue, staged, message, reason=_FOR_THE_DEBT, keep_reason=True)
    return lands(finish, staged, PARK) or FinishOutcome.PARKED


def _stopped(
    finish: LandedFinish,
    outcome: _commit_models.CommitOutcome,
    observed: ProofReading | None = None,
) -> FinishOutcome | None:
    """None where `outcome` prepared or landed; what the finish stops at otherwise, logged.

    A refusal that names a record the evidence is bound through read that
    record moved, and is appended to `observed` as that movement (`_BOUND_MOVED`).
    """
    stopped = _UNLANDED.get(outcome.status)
    if stopped is not None:
        log.warning(
            "issue=#%d a write finishing its landed base rewrite of %.8s did not land (%s); "
            "posting, relabeling, and clearing nothing behind it",
            finish.issue.number, finish.head, (outcome.refusal or outcome.status).value,
        )
    if observed is not None and _BOUND.intersection(outcome.fields):
        observed.observes(_BOUND_MOVED)
    return stopped
