# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one automated review is about, and what an approval of it covers.

A reviewer reads four things at once: the pull request, the commit it stands
on, the requirements revision it was handed, and the developer report it was
handed beside the diff. Any of them can move while the others stand still -- a
report-only fix round puts a new report on the very commit the last reviewer
approved -- so a verdict is recorded against all four, and nothing keyed on a
commit alone may stand in for a review of a report that commit has since
acquired.

The three records spelled here, who writes each and when, and what an approval
is held to, are under `review_subject` at `docs/state-machine.md#pinned-state`
("Pinned state").
"""
from __future__ import annotations

from dataclasses import dataclass

from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.pull_request_reports import ReportLocation
from orchestrator.typed_values import (
    pinned_formats as _formats,
    pinned_keys as _pinned_keys,
    pinned_values as _pinned_values,
)
from orchestrator.workflow.engine import report_settlement_state as _settlement

# The subject the latest reviewer launch was for, written before the spawn so an
# operator can read which report the round is about.
REVIEW_SUBJECT = "review_subject"

# The subject the latest approval covers.
APPROVED_SUBJECT = "review_approved_subject"

# The subject the latest reviewer that RETURNED was handed: `review_subject` goes
# down ahead of the launch, so it may name one no reviewer ever read.
RETURNED_SUBJECT = "review_returned_subject"

_PR = "pr"

_SHA = "sha"

_REQUIREMENTS = "requirements"

_REPORT_REVISION = "report_revision"

_REPORT_CONTENT = "report_content"

# The widest a head, a requirements revision, or a report digest is recorded
# at, which is what the widest subject holds each of them to.
_WIDEST_HEX = "f" * max(*_formats.COMMIT_LENGTHS, *_formats.DIGEST_LENGTHS)

# Every member a recorded subject carries, and nothing else.
_MEMBERS = frozenset((_PR, _SHA, _REQUIREMENTS, _REPORT_REVISION, _REPORT_CONTENT))

# The two head-keyed stamps of the ready ping an approval retires: the head a
# human was last pinged for, and the ping recorded as about to be posted, whose
# receipt a comment already carrying it is recovered by.
_READY_PING_SHA = "ready_ping_sha"

_READY_PING_PENDING = "ready_ping_pending"

# The receipt a docs pass leaves the completion it still owes, and the lease
# beside it naming the head that pass was entered on.
_DOCS_RECEIPT = ("docs_settled_sha", "docs_settled_lease")


@dataclass(frozen=True)
class ReviewReport:
    """The developer report one review answers to.

    `text` is the whole settled revision, re-read -- never an excerpt -- where
    a reviewer is handed it, and empty where a subject is built for its
    identity alone. `source_sha` and `requirements_revision` are the commit and
    requirements that report claims to be about, whatever the subject stands on.
    """

    text: str
    report_revision: int
    content_revision: str
    source_sha: str
    requirements_revision: str
    location: ReportLocation


@dataclass(frozen=True)
class ReviewSubject:
    """The pull request, head, requirements, and report one review is of.

    `report` is None for a subject with no developer report, a shape that still
    reads back as a subject.
    """

    pr_number: int | None
    commit: str
    requirements_revision: str
    report: ReviewReport | None = None

    @property
    def report_identity(self) -> tuple:
        """The pull request number, the report revision, and the report's content digest, as an approval compares them.

        The last two are None for a subject with no report.
        """
        if self.report is None:
            return (self.pr_number, None, None)
        return (
            self.pr_number,
            self.report.report_revision,
            self.report.content_revision,
        )

    def is_on_pull_request(self, pr_number: object) -> bool:
        """Whether `pr_number` names, as a whole number, the very pull request this subject is on.

        Each is read as a recorded pull request is (`pinned_values.as_identity`)
        before they are compared: Python's `==` calls `True` the pull request
        `1` and a float the whole number it equals, and a verdict carried out
        on a pull request named either way would post and push where no record
        says anything was reviewed.
        """
        named = _pinned_values.as_identity(pr_number)
        return named is not None and named == _pinned_values.as_identity(self.pr_number)

    @classmethod
    def widest(cls) -> ReviewSubject:
        """The subject whose record is the widest any of the three can be written at.

        For a measurement, never for a write: every member at the widest this
        domain records it, so a comment with room for this record has room
        for any subject a review hands over, returns over, or approves.
        Written through `recorded` like every real one, so a member added
        there moves it.
        """
        return cls(
            pr_number=_pinned_values.MAX_RECORDED_NUMBER,
            commit=_WIDEST_HEX,
            requirements_revision=_WIDEST_HEX,
            report=ReviewReport(
                text="",
                report_revision=_pinned_values.MAX_RECORDED_NUMBER,
                content_revision=_WIDEST_HEX,
                source_sha=_WIDEST_HEX,
                requirements_revision=_WIDEST_HEX,
                location=ReportLocation(pr_number=_pinned_values.MAX_RECORDED_NUMBER),
            ),
        )

    @classmethod
    def identity_recorded_in(cls, recorded: object) -> tuple | None:
        """The `report_identity` of `recorded`, or None where `_RecordedSubject.read` refuses it."""
        whole = _RecordedSubject.read(recorded)
        if whole is None:
            return None
        return (whole.pr_number, whole.report_revision, whole.content_revision)

    @classmethod
    def commit_recorded_in(cls, recorded: object) -> str | None:
        """The head a `recorded` object names, or None where `_RecordedSubject.read` refuses it."""
        whole = _RecordedSubject.read(recorded)
        return None if whole is None else whole.commit

    @classmethod
    def requirements_recorded_in(cls, recorded: object) -> str | None:
        """The requirements revision a `recorded` object names, or None where `_RecordedSubject.read` refuses it."""
        whole = _RecordedSubject.read(recorded)
        return None if whole is None else whole.requirements_revision

    def recorded(self) -> dict:
        """The pinned object this subject is written as."""
        _, revision, digest = self.report_identity
        return {
            _PR: self.pr_number,
            _SHA: self.commit,
            _REQUIREMENTS: self.requirements_revision,
            _REPORT_REVISION: revision,
            _REPORT_CONTENT: digest,
        }


@dataclass(frozen=True)
class _RecordedSubject:
    """Every member one recorded subject names, each read as its writer spells it."""

    pr_number: int | None
    commit: str
    requirements_revision: str
    report_revision: int | None
    content_revision: str | None

    @classmethod
    def read(cls, recorded: object) -> _RecordedSubject | None:
        """Every member a recorded subject names, read together, or None.

        Read whole or not at all: exactly the members
        `ReviewSubject.recorded` writes, each in the shape it spells them -- a
        pull request that is a number or `null` for none, a requirements
        revision that is a whole digest or "", and the report's revision and
        digest, both `null` for a subject with no report. The head is read off
        the pull request, so a subject naming one names its whole commit id,
        and a subject naming none has "" for a head and no report either.
        Anything else -- a member missing or one nothing writes, a head that
        is no commit or none under a pull request, half a report -- is a
        truncation or a hand edit, and read as an approval it would stand
        behind a ping for a subject nobody can name.
        """
        if not isinstance(recorded, dict) or set(recorded) != _MEMBERS:
            return None
        whole = cls(
            pr_number=_pinned_values.as_identity(recorded[_PR]),
            commit=recorded[_SHA],
            requirements_revision=recorded[_REQUIREMENTS],
            report_revision=_pinned_values.as_recorded_number(recorded[_REPORT_REVISION]),
            content_revision=_formats.as_hex(
                recorded[_REPORT_CONTENT], _formats.DIGEST_LENGTHS,
            ),
        )
        read_whole = (
            whole.pr_number is not None or recorded[_PR] is None,
            whole.requirements_revision == "" or _formats.as_hex(
                whole.requirements_revision, _formats.DIGEST_LENGTHS,
            ),
            # Both report members read, or both are `null`.
            None not in (whole.report_revision, whole.content_revision)
            or (recorded[_REPORT_REVISION], recorded[_REPORT_CONTENT]) == (None, None),
            # Under no pull request, no head and no report read off one; under
            # one, its whole head.
            whole.commit == "" and whole.report_revision is None
            if whole.pr_number is None
            else _formats.as_hex(whole.commit, _formats.COMMIT_LENGTHS),
        )
        return whole if all(read_whole) else None


def record_reviewed(state: PinnedState, subject: ReviewSubject) -> None:
    """Stage the subject a reviewer is about to be handed; the caller writes."""
    state.set(REVIEW_SUBJECT, subject.recorded())


def record_approved(state: PinnedState, subject: ReviewSubject) -> None:
    """Stage the subject an approval covers, and retire the stamps it replaces.

    The docs verdict, the ready ping, a ping still pending, and the receipt and
    lease an earlier approval's docs pass left unfinished are each keyed on a
    head, and a new approval can be of that very head, so any left standing
    would be read as this approval's own. Each is dropped only where it is set,
    so an issue that never carried one is not given the key. The caller writes.
    """
    state.set(APPROVED_SUBJECT, subject.recorded())
    for stamp in (_pinned_keys.DOCS_VERDICT, _READY_PING_SHA, _READY_PING_PENDING, *_DOCS_RECEIPT):
        if state.get(stamp) is not None:
            state.set(stamp, None)


def approval_covers_current(state: PinnedState) -> bool:
    """Whether the recorded approval was given the report recorded as current.

    Only the pinned records are compared, so a report edited in place at its
    location is for a fresh reading of it (`stages/validating/review_coverage.py`).
    The two report identities (`ReviewSubject.report_identity`) have to agree -- no report on
    either side is agreement, one report on one side is not -- and an approved
    subject or a current report that does not read agrees with nothing. An approval
    with no record at all is one of those: nothing identifies what it was of,
    so it covers no report, and no issue without one either.
    """
    covered = ReviewSubject.identity_recorded_in(state.get(APPROVED_SUBJECT))
    return covered is not None and covered == _current_identity(state)


def _current_identity(state: PinnedState) -> tuple | None:
    """The pull request and the report recorded as current, or None where a report is claimed and cannot be identified.

    No report is an answer only where neither settled key is claimed, since
    read off a damaged record it would match an approval that saw none. Under
    either claim, the current report has to read, and to be about the pull
    request pinned. What the handoff holds is not read.
    """
    pr_number = _pinned_values.as_identity(state.get(_pinned_keys.PR_NUMBER))
    if not _settlement.carries_settled_record(state):
        return (pr_number, None, None)
    current = _settlement.read_current_report(state)
    if current is None or current.subject.pr_number != pr_number:
        return None
    return (pr_number, current.report_revision, current.content_revision)
