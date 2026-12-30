# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pinned comment read afresh before an evidence write is composed, and what a guarded write of it answers.

An artifact post or a pull-request read is long enough for somebody to edit the
pinned comment by hand. Nothing in the state
the tick holds sees it, and a write composed over that state would put
the replaced records back over the edited ones -- a settlement declaring
evidence current for a subject the comment no longer carries, or a retirement
lowering a revision floor the edit raised.

So the comment is read again, and it has to be the comment this tick read and
still carry every record the evidence is bound through (`_BOUND_RECORDS`)
exactly as the state in hand spells them. The same records are the
prerequisites of every write `guarded` captures; a caller may name others
(`rests_on`), held the same way. Any other field its decision reads is no
prerequisite.
The comparison is the commit's, as the comment's JSON spells each record
(`pinned_commit_models`). The records that move are the caller's to refuse over; the fresh reading
comes back with them, since it is the one comment any write may still be laid
over.

A comment that will not read or parse, or is no longer the one the state was
read from, holds: nobody could say what it carries, and a write over it would
pin a second comment or replace one nobody read. A guarded write refused or
never confirmed holds or defers by its outcome (`refusal_of`). Which evidence
writes are guarded so, and what each refusal leaves, are in
`docs/state-machine.md#pinned-state` ("The verification-evidence transaction").
"""
from __future__ import annotations

from collections.abc import Iterable
from types import MappingProxyType

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    pinned_adoption as _adoption,
    pinned_commit as _commit,
    pinned_commit_models as _commit_models,
    report_delivery as _report_delivery,
    report_records as _report_records,
    review_subjects as _review_subjects,
    verification_records as _records,
)
from orchestrator.workflow.engine.report_evidence_models import ReportEvidence, ReportEvidenceVerdict

# Every record the evidence is bound through: the pull request, every record
# a report debt is read from (`report_delivery.REPORT_DEBT`), since a review
# subject stands only while nothing is owed, the settled report, the review subjects -- the approved
# one included, which evidence carried across an approval's squash answers
# through -- the final-documentation completion a run of its final head
# answers for the approved subject through (`final_docs_records`), and this
# domain's own four records and the revision floor beside them.
_BOUND_RECORDS = (
    _pinned_keys.PR_NUMBER,
    *_report_delivery.REPORT_DEBT,
    _report_records.CURRENT_REPORT,
    _report_records.REPORT_HANDOFF,
    _review_subjects.REVIEW_SUBJECT,
    _review_subjects.RETURNED_SUBJECT,
    _review_subjects.APPROVED_SUBJECT,
    _pinned_keys.DOCS_FINAL_PROVENANCE,
    *_records.EVIDENCE_RECORDS,
)

_UNREAD = ReportEvidence(
    ReportEvidenceVerdict.HOLD,
    "the pinned comment could not be read again as the one this tick read",
)

# What every refusal of a guarded write means here, save a moved prerequisite,
# which names the record (`refusal_of`). A write staging a field it never declared
# is this build's own fault; it defers rather than hold every later tick, and
# what it was for stays owed.
_REFUSALS = MappingProxyType({
    _commit_models.CommitRefusal.UNREADABLE: _UNREAD,
    _commit_models.CommitRefusal.MALFORMED: _UNREAD,
    _commit_models.CommitRefusal.UNSUPPORTED: ReportEvidence(
        ReportEvidenceVerdict.HOLD, "the pinned comment carries a record this build does not admit",
    ),
    _commit_models.CommitRefusal.REPLACED: _UNREAD,
    _commit_models.CommitRefusal.MOVED: ReportEvidence(
        ReportEvidenceVerdict.DEFER, "the pinned comment moved while it was being written",
    ),
    _commit_models.CommitRefusal.OWNED_CONFLICT: ReportEvidence(
        ReportEvidenceVerdict.DEFER, "another road wrote a record this write replaces",
    ),
    _commit_models.CommitRefusal.UNDECLARED_WRITE: ReportEvidence(
        ReportEvidenceVerdict.DEFER, "the write staged a record it does not own",
    ),
    _commit_models.CommitRefusal.OVERFLOW: ReportEvidence(
        ReportEvidenceVerdict.DEFER, "the pinned comment has no room for the write",
    ),
    _commit_models.CommitRefusal.INADMISSIBLE: ReportEvidence(
        ReportEvidenceVerdict.DEFER, "the write's own check refused the record it would leave",
    ),
    _commit_models.CommitRefusal.MOVED_BEHIND: ReportEvidence(
        ReportEvidenceVerdict.DEFER, "the issue moved behind the readings its captured completion's recovery took",
    ),
})

_UNCONFIRMED = ReportEvidence(
    ReportEvidenceVerdict.HOLD,
    "the pinned comment was written and the write was never confirmed",
)

# How a refusal of moved bound records reads, around the records it names --
# their names joined, then set between the two halves.
_MOVED_SPELLING = ("the pinned comment's ", " moved since this tick read it")

def guarded(
    state: PinnedState, owned: Iterable[str], rests_on: Iterable[str] = (),
) -> _commit_models.PinnedCommit:
    """The commit `state` guards as it was read: every bound record a prerequisite, and `owned` the caller's to write.

    `rests_on` names further prerequisites; a field the caller's decision
    reads that is neither bound nor named there is none. Captured before
    anything is staged on `state`, as `PinnedCommit.capture` asks.
    """
    return _commit_models.PinnedCommit.capture(
        state, prerequisites=(*_BOUND_RECORDS, *rests_on), owned=owned,
    )


def durable_comment(
    gh: GitHubClient, issue: Issue, state: PinnedState, rests_on: Iterable[str] = (),
) -> tuple[PinnedState | None, ReportEvidence | None]:
    """The comment read afresh, and the refusal its records earn, if any.

    `(comment, None)` where it carries every bound record -- and every one
    `rests_on` names -- as `state` does, `(comment, DEFER)` where one moved,
    and `(None, HOLD)` where it will not read, parse, or be admitted, or is
    not the comment `state` was read from.
    """
    guard = guarded(state, (), rests_on)
    durable = _commit.reread(gh, issue, guard)
    if not isinstance(durable, PinnedState):
        return None, _UNREAD
    moved = guard.moved(durable.state_data)
    if not moved:
        return durable, None
    named = ", ".join(moved)
    return durable, ReportEvidence(ReportEvidenceVerdict.DEFER, named.join(_MOVED_SPELLING))


def lands(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    guard: _commit_models.PinnedCommit,
    staged: PinnedState,
) -> ReportEvidence | None:
    """Commit what `staged` changes over the reading `guard` was captured from, and lay what landed over `state`.

    For a retirement: `guard` taken over the comment read afresh
    (`durable_comment`) before anything was staged on it, and `staged` that
    reading with the retirement staged. None where it landed -- or where the
    comment already reads as `staged`, with nothing sent -- and `state` then
    holds a copy of what the comment reads as (`pinned_adoption.adopts`);
    otherwise the refusal its outcome earns here (`refusal_of`), with `state`
    as it was.
    """
    outcome = _commit.commit(gh, issue, guard, staged.state_data)
    refused = refusal_of(outcome)
    if refused is None:
        _adoption.adopts(state, outcome.reading)
    return refused


def refusal_of(outcome: _commit_models.CommitOutcome) -> ReportEvidence | None:
    """What one guarded write's outcome refuses here: None where it was prepared or landed.

    HOLD where the comment would not read as the one captured, it or what the
    write would leave would not be admitted, or the write was never confirmed: a
    later tick settles it from what the record then carries. Every other
    refusal defers, with nothing written.
    """
    if outcome.status is _commit_models.CommitStatus.UNCONFIRMED:
        return _UNCONFIRMED
    if outcome.refusal is None:
        return None
    if outcome.refusal is _commit_models.CommitRefusal.PREREQUISITE_CHANGED:
        named = ", ".join(outcome.fields)
        return ReportEvidence(ReportEvidenceVerdict.DEFER, named.join(_MOVED_SPELLING))
    return _REFUSALS[outcome.refusal]
