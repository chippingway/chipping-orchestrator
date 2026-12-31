# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A returned reviewer's verdict, as it is persisted before anything is done with it.

This owner is the record alone -- its shape, its reader, its measurement, and its writers. A verdict is finished
from it rather than from a second reviewer, which could say something else about the same subject. Its members,
and which write puts it down, are in `docs/state-machine.md#pinned-state` ("Pinned state").

The record is additive and fail-closed: an issue without it has no verdict
waiting, and one in any shape this reader refuses is no verdict anybody may
act on, so a fresh reviewer is handed the subject as it stands -- which is why
`records_the_verdict` stages nothing the reader would refuse. It is measured
before it is staged -- a change request's feedback is the reviewer's own words
and has no bound -- and a comment with no room for it goes without the record
rather than past what GitHub accepts.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import (
    pinned_formats as _formats,
    pinned_keys as _pinned_keys,
    pinned_text as _pinned_text,
    pinned_values as _pinned_values,
)
from orchestrator.workflow.engine import (
    comments as _comments,
    report_record_state as _report_record_state,
    review_subjects as _review_subjects,
    run_ledger as _run_ledger,
    run_ledger_values as _run_ledger_values,
    verification_record_state as _record_state,
    verification_records as _records,
)
from orchestrator.workflow.stages.validating import review_records as _review_records

# The two verdicts a returned reviewer's record is written for; a reviewer
# that named neither parks where it returns.
APPROVED = "approved"

CHANGES_REQUESTED = "changes_requested"

_ROUND = "round"

_VERDICT = "verdict"

_SUBJECT = "subject"

_FEEDBACK = "feedback"

_EVIDENCE = "evidence"

_USE = "use"

_RECEIPT = "receipt"

_REVISION = "revision"

_DIGEST = "digest"

_PASSED = "passed"

_COVERS = "covers"

_HANDED = "handed"

_ANCHOR = "anchor"

_VERDICT_MEMBERS = frozenset((_ROUND, _VERDICT, _SUBJECT, _FEEDBACK, _EVIDENCE, _HANDED))

# A handed verdict's, which name the feedback post it was handed over with too.
_HANDED_MEMBERS = _VERDICT_MEMBERS | {_ANCHOR}

# What `drops_the_verdict` drops where its caller names no verdict it holds.
_WHICHEVER = object()

_CLAIM_MEMBERS = frozenset((_USE, _RECEIPT, _REVISION, _DIGEST, _PASSED, _COVERS))


class EvidenceUse(StrEnum):
    """How a verdict relies on verification evidence.

    PUBLISHED is a transaction owed to the pull request until it settles: the
    commands the reviewer ran, or what an approval's squash carried
    (`squash_evidence`). REUSED is the current evidence the reviewer was handed
    and named in place of commands of its own.
    """

    PUBLISHED = "published"
    REUSED = "reused"


@dataclass(frozen=True)
class EvidenceClaim:
    """The one piece of evidence a verdict relies on, named exactly.

    `digest` is the evidence digest a reviewer names, `passed` whether at
    least one command ran and every one exited 0, and `covers` whether every
    configured `VERIFY_COMMANDS` command is among them, exactly as configured,
    exiting 0 -- which an approval requires.
    """

    use: EvidenceUse
    receipt: str
    revision: int
    digest: str
    passed: bool
    covers: bool = False

    def recorded(self) -> dict:
        """The pinned object this claim is written as."""
        return {
            _USE: self.use.value,
            _RECEIPT: self.receipt,
            _REVISION: self.revision,
            _DIGEST: self.digest,
            _PASSED: self.passed,
            _COVERS: self.covers,
        }

    @classmethod
    def read(cls, recorded: object) -> EvidenceClaim | None:
        """The claim a recorded object names, read whole, or None."""
        if not isinstance(recorded, dict) or set(recorded) != _CLAIM_MEMBERS:
            return None
        claim = cls(
            use=_pinned_values.as_member(EvidenceUse, recorded[_USE]),
            receipt=recorded[_RECEIPT],
            revision=_pinned_values.as_recorded_number(recorded[_REVISION]),
            digest=_formats.as_hex(recorded[_DIGEST], _formats.DIGEST_LENGTHS),
            passed=recorded[_PASSED],
            covers=recorded[_COVERS],
        )
        read_whole = (
            claim.use is not None,
            claim.revision is not None
            and isinstance(claim.receipt, str)
            and _records.PendingEvidence.receipt_names(claim.receipt, claim.revision),
            claim.digest is not None,
            isinstance(claim.passed, bool),
            isinstance(claim.covers, bool),
        )
        return claim if all(read_whole) else None


@dataclass(frozen=True)
class ReturnedVerdict:
    """What one returned reviewer decided, and the evidence its verdict relies on.

    `subject` is the review subject exactly as `review_subjects` records it,
    `handed` the agent-run count a change request was handed on, or None, and
    `anchor` the id of the feedback comment it was handed over with, or None
    -- on a handoff recorded before it anchored its post as much as on a
    verdict never handed.
    """

    round_n: int
    verdict: str
    subject: dict
    feedback: str = ""
    evidence: EvidenceClaim | None = None
    handed: int | None = None
    anchor: int | None = None

    def recorded(self) -> dict:
        """The pinned object this verdict is written as; `anchor` only where it names a post."""
        recorded = {
            _ROUND: self.round_n,
            _VERDICT: self.verdict,
            _SUBJECT: self.subject,
            _FEEDBACK: self.feedback,
            _EVIDENCE: None if self.evidence is None else self.evidence.recorded(),
            _HANDED: self.handed,
        }
        if self.anchor is not None:
            recorded[_ANCHOR] = self.anchor
        return recorded

    @classmethod
    def read(cls, recorded: object) -> ReturnedVerdict | None:
        """The verdict a recorded object names, read whole, or None."""
        if not isinstance(recorded, dict) or set(recorded) not in (_VERDICT_MEMBERS, _HANDED_MEMBERS):
            return None
        claimed = recorded[_EVIDENCE]
        evidence = None if claimed is None else EvidenceClaim.read(claimed)
        handed = _pinned_values.as_count(recorded[_HANDED])
        returned = cls(
            round_n=_pinned_values.as_count(recorded[_ROUND]),
            verdict=recorded[_VERDICT],
            subject=recorded[_SUBJECT],
            feedback=recorded[_FEEDBACK],
            evidence=evidence,
            handed=handed,
            anchor=_pinned_values.as_recorded_number(recorded.get(_ANCHOR)),
        )
        read_whole = (
            returned.round_n is not None,
            # Never wider than the count the handoff's room is reserved at.
            recorded[_HANDED] is None or (handed is not None and handed <= _pinned_values.MAX_RECORDED_NUMBER),
            # An anchor only beside a handoff, naming a comment by an id no
            # wider than the one the handoff's room is reserved at. A handoff
            # beside none is one recorded before handoffs anchored their post.
            _ANCHOR not in recorded or recorded[_HANDED] is not None,
            _ANCHOR not in recorded or returned.anchor is not None,
            # Only a change request is ever handed to a developer, or hands
            # it words: an approval's feedback is written empty.
            recorded[_HANDED] is None or returned.verdict == CHANGES_REQUESTED,
            returned.verdict == CHANGES_REQUESTED or returned.feedback == "",
            returned.verdict in (APPROVED, CHANGES_REQUESTED),
            _review_subjects.ReviewSubject.identity_recorded_in(returned.subject) is not None,
            # The feedback is posted as a comment, so words UTF-8 cannot
            # carry would raise on the post it is kept for.
            isinstance(returned.feedback, str) and _pinned_text.carries_utf8(returned.feedback),
            evidence is not None or claimed is None,
        )
        return returned if all(read_whole) else None

    def said(self) -> tuple:
        """What its reviewer said -- round, verdict, subject, and feedback -- apart from any claim or handoff."""
        return (self.round_n, self.verdict, self.subject, self.feedback)

    def reads_back(self) -> bool:
        """Whether this verdict, written, reads back as exactly itself.

        What the record holds is the reviewer's own -- its words above all --
        and a verdict whose record its reader refuses, words UTF-8 cannot carry
        say, is no verdict a later tick can finish, however much room the
        comment has for it.
        """
        return ReturnedVerdict.read(self.recorded()) == self

    def claims_exactly(self, pending: _records.PendingEvidence | None) -> bool:
        """Whether `pending` is exactly the transaction this verdict relies on, or None where it relies on none.

        A published claim names one transaction by its receipt, revision, evidence digest, and pass
        flag, and only that transaction can settle it: persisted without it,
        or beside another, the verdict would rely on evidence nothing will ever
        publish. No claim, and a reuse, claim no transaction, so one staged
        beside them is evidence no verdict relies on.
        """
        claim = self.evidence
        if claim is None or claim.use is not EvidenceUse.PUBLISHED:
            return pending is None
        return pending is not None and (
            pending.receipt, pending.revision, pending.content_revision, pending.passed,
        ) == (claim.receipt, claim.revision, claim.digest, claim.passed)

    def fits_beside(self, state: PinnedState, pending: _records.PendingEvidence | None) -> bool:
        """Whether `state` has room for this verdict at its handoff, and for `pending` recorded and settled beside it.

        The transaction is measured here whichever way its record is accepted:
        an identical retry of the one `state` already carries is accepted
        without being measured again, and the comment may have filled since.
        """
        reserved = self.at_its_handoff(state)
        if pending is None:
            return _report_record_state.fits_the_comment(reserved.state_data)
        if not _record_state.record_pending_evidence(reserved, pending):
            return False
        settled = _record_state.settled_payload(reserved, pending)
        if settled is None:
            return False
        reserved_fits = _report_record_state.fits_the_comment(reserved.state_data)
        return reserved_fits and _report_record_state.fits_the_comment(settled)

    def at_its_handoff(self, state: PinnedState) -> PinnedState:
        """A copy of `state` carrying this verdict as the widest write it is part of; never written.

        A change request goes down again as handed -- at an agent-run count,
        beside the anchor of the feedback it posted, which the comment's ledger
        records too -- and is still pinned when the developer's launch charges
        the run ledger and then starts, composed over that very comment, the
        start recording the count the launch is owed at. So each is reserved at
        the widest a recorded number or fingerprint is spelled, the charge and
        its start through the ledger's own writers, measured as the start
        leaves them. A request already handed
        names its post -- measured as the handoff's own commit, staged behind
        that post -- so the ledger records that very id rather than reserving
        one more: the entry the commit lands, once, and no wider, so the
        commit asks no more room than its preparation before the post did. An
        approval is never handed, and is measured as it is.
        """
        reserved = PinnedState(comment_id=state.comment_id, state_data=dict(state.state_data))
        written = self
        if self.verdict == CHANGES_REQUESTED:
            widest = _pinned_values.MAX_RECORDED_NUMBER
            written = replace(self, handed=widest, anchor=widest)
            reserved.set(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID, widest)
            if self.anchor is None:
                _comments._reserve_comment_slot(reserved, widest)
            else:
                _comments._track_orchestrator_comment(reserved, self.anchor)
            # The charge adds one to the count it finds.
            reserved.set(_run_ledger_values.AGENT_RUNS_USED, widest - 1)
            _run_ledger._reserve_run(reserved, _review_records._WIDEST_FINGERPRINT)
            _run_ledger._start_reserved_run(reserved, widest)
        reserved.set(_pinned_keys.REVIEW_RETURNED_VERDICT, written.recorded())
        return reserved


def read_returned_verdict(state: PinnedState) -> ReturnedVerdict | None:
    """The verdict this issue has waiting, or None for none readable."""
    return ReturnedVerdict.read(state.get(_pinned_keys.REVIEW_RETURNED_VERDICT))


def records_the_verdict(
    state: PinnedState,
    returned: ReturnedVerdict,
    pending: _records.PendingEvidence | None = None,
) -> bool:
    """Stage `returned` and the transaction `pending` it claims where they fit; False, untouched, where not.

    Refused outright unless the record reads back as `returned` exactly
    (`ReturnedVerdict.reads_back`) and unless `pending` is exactly what the
    verdict claims
    (`ReturnedVerdict.claims_exactly`) -- and where it is a handoff beside no
    post, which reads only as a handoff wrote it before it anchored its post
    and whose launch is held for good. Measured at the verdict's handoff,
    and the transaction over that -- its own record and the write that
    settles it (`ReturnedVerdict.fits_beside`) -- since GitHub would refuse a
    settlement or a handoff past what one comment holds. The caller writes.
    """
    staged = returned.reads_back() and returned.claims_exactly(pending)
    staged = staged and (returned.handed is None or returned.anchor is not None)
    if not (staged and returned.fits_beside(state, pending)):
        return False
    if pending is not None and not _record_state.record_pending_evidence(state, pending):
        return False
    state.set(_pinned_keys.REVIEW_RETURNED_VERDICT, returned.recorded())
    return True


def hands_off(state: PinnedState, runs_used: int, anchor: int) -> None:
    """Stage the waiting verdict as handed to `workflow:fixing` at `runs_used`, behind the feedback posted as `anchor`.

    The pinned replay anchor is staged with it, naming that same post. Where no
    verdict reads as waiting nothing is staged. The caller writes.
    """
    waiting = read_returned_verdict(state)
    if waiting is not None:
        handed_over = replace(waiting, handed=runs_used, anchor=anchor)
        state.set(_pinned_keys.REVIEW_RETURNED_VERDICT, handed_over.recorded())
        state.set(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID, anchor)


def drops_the_verdict(state: PinnedState, *, only: object = _WHICHEVER) -> bool:
    """Stage the end of the verdict this issue had waiting; whether anything was staged.

    Only where the key is present, so an issue that never carried one is not
    given it. `only`, where given, is the verdict the caller holds, and the
    waiting one is dropped only where it reads as exactly that: a verdict
    another road put in its place since, carried onto `state` by a reading of
    the comment, is that road's to finish, not the caller's to drop. None
    holds no verdict and drops nothing -- not even a record no reader can
    take, which reads as none too, but is another road's all the same, or a
    hand edit's, and is left exactly as it stands. The caller writes.
    """
    if not state.carries(_pinned_keys.REVIEW_RETURNED_VERDICT) or only is None:
        return False
    if only is not _WHICHEVER and read_returned_verdict(state) != only:
        return False
    state.set(_pinned_keys.REVIEW_RETURNED_VERDICT, None)
    return True
