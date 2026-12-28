# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one workflow verification-evidence transaction is recorded as.

Evidence is a run's commands and results bound to everything that says what
they are evidence ABOUT. The run is bound at the moment it is recorded,
because every member of that binding is something a later tick could read for
itself and get a different answer from: the pull request, the branch and the
head it stands on, the requirements the issue carries, the developer report
and the review subject that report settled into, the commit and full tree the
commands ran on, and the verification context they ran under. Frozen here, a
moved head, an edited issue, a new report, or a changed `VERIFY_COMMANDS` is a
disagreement whoever later proves the record can see rather than a publication
it makes anyway.

Four records rather than one, mirroring the developer report's, because they
answer different questions and live for different lengths of time. PENDING is
the transaction: the run and its binding, written before any artifact is
posted and dropped by the write that settles it. CURRENT is the evidence the
pull request carries now, and nothing but a proved settlement may write it.
HISTORY is the latest earlier records, in revision order -- each superseded by
a later settlement, invalidated by a reader that proved the world moved past
it, or abandoned before it ever settled -- each with its whole binding, so older
evidence is kept as history, still saying which report and review it answered
for, rather than relabelled as a run on something newer. HANDOFF is the receipt
that one transaction finished, and it is what turns a replay into a no-op.
Beside them sits the revision FLOOR, the highest revision any transaction on
this issue was recorded under: a record can be damaged, dropped, or evicted
from the bounded history, and the revision it spent -- one its artifact may
already carry on the pull request -- must outlive it.

The binding EXTENDS the report records rather than forking them. What the
evidence is written for is the report domain's own `ReportSubject`: the
repository, the pull request, the branch, the head the evidence is written
for, and the requirements revision -- written and read by the same owner a
report transaction's subject is. The review subject is the validating stage's
own recorded object (`review_subjects`), carried exactly as it is written
there, so the report revision and digest it names are the ones the approval
readers compare. What the run adds is the tested commit and tree, the context
revision, and who witnessed it.

Every record is additive. An issue carrying none of these keys has no pending
transaction, no current evidence, no history, and no handoff, which is what
every issue that predates them says without a migration having reached it.

The dispatcher reconciles a recorded transaction directly behind the
developer report's (`verification_transaction`): it proves the whole binding
(`verification_proof`), publishes the artifact, and settles it. A reader about
to rely on current evidence proves it and its artifact again
(`verification_proof.current_evidence_verdict`), and evidence reaches another
head only through a carry-forward decision (`verification_carry_forward`). The
live producers are four: a returned reviewer's declared commands, which the
returned-verdict record stages (`stages/validating/review_verdicts.py`) in the
write that persists the verdict; the carry-forward an approval's squash
records onto the head it published (`stages/validating/squash_evidence.py`),
in the write settling the squash's handoff -- of the run the approval's verify
gate made on the approved head where `verification_local_runs` binds it, and
of the evidence the approval rests on otherwise; the fresh run or carry a
landed automatic base rewrite's finish records for its rewritten head ahead
of its route (`rewrite_finish_evidence`); and a final docs pass's run of the
docs commit it published, which its verification
(`stages/documenting/final_verification.py`) records beside the
final-documentation completion naming it, in the completion's own write
(`stages/documenting/final_completion.py`) -- the one record that lets a run
answer for the approved review at a head that review is not about
(`final_docs_records`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

from orchestrator.github import developer_reports as _reports, verification_evidence as _evidence
from orchestrator.github.verification_artifacts import VerificationArtifact
from orchestrator.workflow.engine import report_records as _report_records, review_subjects as _review_subjects
from orchestrator.workflow.state import WorkflowLabel

# The transaction this issue has outstanding, `null` once it has settled.
PENDING_EVIDENCE = "verification_evidence_pending"

# The evidence the pull request carries now, `null` once it was invalidated.
CURRENT_EVIDENCE = "verification_evidence_current"

# The latest earlier records in revision order, bounded by `verification_settlement_state`.
EVIDENCE_HISTORY = "verification_evidence_history"

# The receipt that one transaction finished.
EVIDENCE_HANDOFF = "verification_evidence_handoff"

# The highest revision any transaction on this issue was recorded under.
REVISION_FLOOR = "verification_evidence_revision"

# Every record a verification transaction, its settlement, or its retirement
# writes: the four records and the revision floor beside them.
EVIDENCE_RECORDS = (PENDING_EVIDENCE, CURRENT_EVIDENCE, EVIDENCE_HISTORY, EVIDENCE_HANDOFF, REVISION_FLOOR)

# How a transaction's receipt is spelled: the issue, the revision it was minted
# under, and a fresh nonce.
RECEIPT = "issue-{issue}-verification-{revision}-{nonce}"

_RECEIPT_SPELLING = re.compile(
    "issue-[1-9][0-9]*-verification-(?P<revision>[1-9][0-9]*)-[0-9a-f]{32}",
)


class Retirement(StrEnum):
    """Why a record left the place it held and became history.

    SUPERSEDED is current evidence a later settlement replaced. INVALIDATED is
    current evidence a reader proved the world has moved past -- a head, a
    tree, a context, requirements, or a report -- with nothing yet to replace
    it. ABANDONED is a transaction that never settled: replaced by a later one,
    left behind by a pull request that ended, or older than evidence that
    already settled. An abandoned transaction may still have posted its
    artifact, which stays on the pull request as history too.
    """

    SUPERSEDED = "superseded"
    INVALIDATED = "invalidated"
    ABANDONED = "abandoned"


@dataclass(frozen=True)
class EvidenceTarget:
    """What one piece of evidence answers for.

    `publication` names the repository, the pull request, the branch, the head
    the evidence is written for, and the requirements revision, in the report
    domain's own shape, so both transactions are proved against a pull request
    by the same readers. Its `source_sha` is that head -- the commit the pull
    request has to be STANDING on for the evidence to be current, which is not
    necessarily the one the commands ran on.

    `subject` is the review subject exactly as `review_subjects` records it:
    the pull request, a head, a requirements revision, and the developer
    report's revision and digest. It is never mutated.
    """

    publication: _report_records.ReportSubject
    subject: dict[str, Any]

    @property
    def target_head(self) -> str:
        """The head the pull request has to stand on for this evidence to be current."""
        return self.publication.source_sha

    @property
    def subject_commit(self) -> str | None:
        """The head the review subject names, or None where the subject will not read."""
        return _review_subjects.ReviewSubject.commit_recorded_in(self.subject)

    @property
    def subject_identity(self) -> tuple | None:
        """The pull request and report revision the subject names, or None."""
        return _review_subjects.ReviewSubject.identity_recorded_in(self.subject)

    @property
    def subject_requirements(self) -> str | None:
        """The requirements revision the subject names, or None."""
        return _review_subjects.ReviewSubject.requirements_recorded_in(self.subject)


@dataclass(frozen=True)
class EvidenceBinding:
    """A run bound to what it is evidence about and who witnessed it.

    `tested_sha` and `tested_tree` are the commit the commands ran on and its
    full tree identity. They equal the target head and its tree for a fresh
    run; for evidence carried forward they stay the commit that was actually
    tested, and only the target moves -- a run is never relabelled as one on a
    commit it did not run on. `context_revision` is the verification context
    the commands ran under: the verify runner's digest of the commands and
    their timeout (`git/verification/models.py`).
    """

    target: EvidenceTarget
    source: _evidence.EvidenceSource
    tested_sha: str
    tested_tree: str
    context_revision: str

    def retargeted(self, target_head: str) -> EvidenceBinding:
        """This binding answering for another head, the tested run unchanged.

        A reviewer's account retargeted is a copy of the settled evidence it
        was published as (`carries_a_copy`), never a run of its own.
        """
        publication = replace(self.target.publication, source_sha=target_head)
        return replace(self, target=replace(self.target, publication=publication))

    @property
    def carries_a_copy(self) -> bool:
        """Whether this binding answers for another head than the one a reviewer's account ran on.

        A reviewer returns an account of the head it was handed, so the only
        road that binds one to another head is a carry of the settled
        evidence it became, which copies that evidence's artifact. Such a
        binding answers only while that artifact still says what was copied,
        so a transaction carrying it has to name the evidence it copied.
        """
        return self.source is _evidence.EvidenceSource.REVIEWER_REPORTED and (
            self.tested_sha != self.target.target_head
        )


@dataclass(frozen=True)
class PendingEvidence:
    """One transaction, recorded before its artifact is posted.

    `receipt` names the transaction: a retry carries it and finds whatever an
    earlier attempt landed, including a post whose response was lost.
    `revision` orders artifacts on one pull request. `commands` are the run's
    own transcript, in the order the commands ran, and nothing is counted or
    inferred from them beyond whether every one of them exited 0.

    A failing transcript is a transaction like any other: a reviewer's account
    of a command that failed is evidence that it failed, and `passed` says so.
    Which runs a producer may bind is the producer's rule -- a local
    `VERIFY_COMMANDS` run binds only when it passed (`verification_local_runs`).

    `copied_from` is the receipt of the settled evidence whose artifact a
    carry copied `commands` from (`verification_carry_forward`), and None for
    every other transaction, a carried local run included. The copy answers
    only while that artifact still says it, so the reconciliation holds the
    carry to it until it settles (`verification_current.copied_source_verdict`).
    A reviewer's account carried to another head is only ever such a copy
    (`EvidenceBinding.carries_a_copy`), so a record of one naming no source
    reads as damage rather than as a carry nobody holds to anything.
    """

    receipt: str
    revision: int
    binding: EvidenceBinding
    commands: tuple[_evidence.VerifiedCommand, ...]
    copied_from: str | None = None

    @classmethod
    def receipt_names(cls, receipt: str, revision: int) -> bool:
        """Whether `receipt` is spelled as a transaction minted under `revision`'s is.

        Every record carries the receipt of the transaction it came from, so
        every reader holds the receipt to the record's own revision. Bound, an
        earlier transaction's receipt cannot come back under a later revision
        once the bounded history has forgotten it -- the publication would
        find that transaction's artifact under the receipt and read it as its
        own post, edited beyond recognition -- and a settled record cannot
        name one transaction by its receipt and another by its revision.
        """
        spelled = _RECEIPT_SPELLING.fullmatch(receipt)
        return spelled is not None and spelled.group("revision") == str(revision)

    @property
    def passed(self) -> bool:
        """Whether at least one command ran and every one that ran exited 0."""
        return bool(self.commands) and all(
            ran.exit_status == 0 for ran in self.commands
        )

    @property
    def content_revision(self) -> str:
        """The digest the published artifact names its evidence by."""
        return _reports.content_digest(_evidence.render_commands(self.commands))

    @property
    def artifact(self) -> VerificationArtifact:
        """The artifact this transaction publishes; `ArtifactRefusedError` if none."""
        binding = self.binding
        publication = binding.target.publication
        return VerificationArtifact(
            repository=publication.repo_slug,
            pr_number=publication.pr_number,
            source=binding.source,
            tested_sha=binding.tested_sha,
            tested_tree=binding.tested_tree,
            target_head=publication.source_sha,
            review_subject=binding.target.subject_commit or "",
            requirements_revision=publication.requirements_revision,
            context_revision=binding.context_revision,
            artifact_revision=self.revision,
            receipt=self.receipt,
            commands=self.commands,
        )


@dataclass(frozen=True)
class CurrentEvidence:
    """The evidence the pull request carries now.

    Carries no commands: the artifact on the pull request holds them, at
    `comment_id`, under `content_revision` -- which is also the revision a
    reviewer names when it reuses this evidence rather than running anything.
    """

    receipt: str
    revision: int
    binding: EvidenceBinding
    content_revision: str
    comment_id: int
    passed: bool


@dataclass(frozen=True)
class HistoricalEvidence:
    """One earlier record, kept whole as what it was and why it stopped being it.

    The binding is kept entire -- the pull request, branch, and head it
    answered for, the requirements, the review subject with the developer
    report's revision and digest, the witness, and the tested commit, tree, and
    context -- because the artifact on the pull request names only the review
    subject's head, and a retirement that dropped the rest would leave history
    unable to say which report and review the evidence answered for.

    `comment_id` is None exactly for an abandoned transaction, which never
    held one; its artifact may still be on the pull request under `receipt`.
    Superseded and invalidated evidence was current, and carries the comment
    its settlement recorded.
    """

    receipt: str
    revision: int
    binding: EvidenceBinding
    content_revision: str
    passed: bool
    retired: Retirement
    comment_id: int | None = None

    @classmethod
    def of(
        cls, record: PendingEvidence | CurrentEvidence, retired: Retirement,
    ) -> HistoricalEvidence:
        """The history entry one pending or current record leaves when retired."""
        return cls(
            receipt=record.receipt,
            revision=record.revision,
            binding=record.binding,
            content_revision=record.content_revision,
            passed=record.passed,
            retired=retired,
            comment_id=getattr(record, "comment_id", None),
        )


@dataclass(frozen=True)
class EvidenceHandoff:
    """The receipt one finished transaction leaves behind.

    `settled_under` is the workflow label the issue carried as the settlement
    landed, read off the issue afresh; None where it could not be read.
    """

    receipt: str
    pr_number: int
    revision: int
    target_head: str
    settled_under: WorkflowLabel | None = None
