# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A returned reviewer's verdict, and the evidence claim a verdict or an approval rests on, as each is pinned.

This owner is the two records alone: their members and their readers. `ReturnedVerdict` is what
`review_returned_verdict` holds, and `EvidenceClaim` is its `evidence` member and, under `APPROVED_EVIDENCE`, the
claim the recorded approval rests on. Which write puts each down is in `docs/state-machine.md#pinned-state`
("Pinned state").

Both are read whole or not at all: a record in any shape its reader refuses is no verdict, and no claim, anybody
may act on.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from orchestrator.typed_values import (
    pinned_formats as _formats,
    pinned_text as _pinned_text,
    pinned_values as _pinned_values,
)
from orchestrator.workflow.engine import review_subjects as _review_subjects, verification_records as _records

# The evidence claim the recorded approval rests on, beside the approved subject.
APPROVED_EVIDENCE = "review_approved_evidence"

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

_CLAIM_MEMBERS = frozenset((_USE, _RECEIPT, _REVISION, _DIGEST, _PASSED, _COVERS))


class EvidenceUse(StrEnum):
    """How a verdict relies on verification evidence.

    PUBLISHED is a transaction owed to the pull request until it settles: the
    commands the reviewer ran, or what an approval's squash carried
    (`stages/validating/squash_evidence`). REUSED is the current evidence the reviewer was handed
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
