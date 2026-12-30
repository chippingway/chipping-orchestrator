# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one developer-report publication transaction is recorded as.

Four records rather than one, because they answer different questions and have
different lifetimes: a DELIVERED report is a completed run's own output, a
PENDING transaction is that report bound to the publication it goes onto, a
CURRENT report is the one settled last, and a HANDOFF is the
receipt of the transaction that settled it. `HandedRun` beside them is no record
at all: it is what a caller tells the recording about the run. When each is
written and dropped is in `docs/state-machine.md#pinned-state`
("Pinned state").
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from orchestrator.github.pull_request_reports import ReportLocation
from orchestrator.workflow.engine.pinned_commit_models import ABSENT
from orchestrator.workflow.state import WorkflowLabel

DELIVERED_REPORT = "developer_report_delivery"
PENDING_REPORT = "developer_report_pending"
CURRENT_REPORT = "developer_report_current"
REPORT_HANDOFF = "developer_report_handoff"

# Whether the transaction that handoff describes was a FIXING round's, which its
# settlement cannot hand back itself, since that moves a label. It is spelled
# here because any settlement may write it, whichever stage reads it.
SETTLED_ROUND = "fixing_round_settled"


class ReportMode(StrEnum):
    """Which of the two things a transaction has left to do.

    PUBLISH carries the report text and owes GitHub a comment. VERIFY carries
    no text at all: the developer read a report somebody else published and
    what is owed is a fresh read of that exact location, whose content still
    has to hash to the revision it was verified at. The two are separate
    members rather than "text or no text" because what an empty text MEANS
    differs between them -- for one it is a record too damaged to act on, for
    the other it is the ordinary shape.
    """

    PUBLISH = "publish"
    VERIFY = "verify"


@dataclass(frozen=True)
class ReportSubject:
    """What a report is about, and the only place it may be published.

    Every member is frozen by the time the transaction is recorded, because
    every one of them is something a later tick could otherwise read for
    itself and get a different answer from. `repo_slug` and `pr_number` are
    what keep a recovered transaction from publishing onto a pull request
    somebody opened in its place; `branch` is the other half of naming a
    publication, since a pull request standing on the commit says nothing
    about where the work would have been pushed; `source_sha` is the commit
    the report reports ON; and `requirements_revision` is the one the delivered
    report froze.
    """

    repo_slug: str
    pr_number: int
    branch: str
    source_sha: str
    requirements_revision: str


@dataclass(frozen=True)
class DeliveredReport:
    """One completed run's report, before it is bound to a publication.

    Everything the RUN settles and nothing the publication does.
    `requirements_revision` is the one member of a subject among them: the
    issue content the run's handoff named, or the pinned baseline where it named
    none (`report_minting.report_requirements`).

    `receipt` and `report_revision` are minted with the record, so the
    transaction bound later carries the receipt a retry looks for its own
    comment under. Every other member is what the transaction carries unchanged.
    """

    receipt: str
    report_revision: int
    mode: ReportMode
    route: WorkflowLabel
    requirements_revision: str
    report: str = ""
    location: ReportLocation | None = None
    content_revision: str = ""
    watermarks: tuple = ()
    spends: tuple = ()

    def bound_to(self, subject: ReportSubject) -> PendingReport:
        """The transaction this report becomes, bound to one subject.

        Spelled once, beside both records, so the acceptance that reserves what
        the transaction will cost and the binding that records it build one
        shape.
        """
        return PendingReport(
            receipt=self.receipt,
            subject=subject,
            report_revision=self.report_revision,
            mode=self.mode,
            route=self.route,
            report=self.report,
            location=self.location,
            content_revision=self.content_revision,
            watermarks=self.watermarks,
            spends=self.spends,
        )


@dataclass(frozen=True)
class PendingReport:
    """One publication transaction, recorded before its report is posted or re-read.

    `receipt` names the transaction rather than the report
    (`github/developer_reports.DeveloperReport`).

    `report` is the complete text for a PUBLISH, empty for a VERIFY.
    `location` and `content_revision` are the other way round -- the exact
    place a VERIFY read its report and the digest it read there, and nothing
    for a PUBLISH.

    `watermarks` and `spends` are the bookkeeping this transaction owes if it
    completes, recorded here because the run that earned them is gone by the
    time anything can apply them: the feedback the run actually consumed, and
    the reviewer round or fix bookmarks its route closes. Both are
    `((field, value), ...)`, each pair bounded by the vocabulary its own
    reader holds.
    """

    receipt: str
    subject: ReportSubject
    report_revision: int
    mode: ReportMode
    route: WorkflowLabel
    report: str = ""
    location: ReportLocation | None = None
    content_revision: str = ""
    watermarks: tuple = ()
    spends: tuple = ()


@dataclass(frozen=True)
class CurrentReport:
    """The report an issue settled last, whoever published it.

    `location` is exact in both halves
    (`github/pull_request_reports.ReportLocation`), and `content_revision` is
    what a reread is compared against.

    `mode` is which road settled it, which a reread is held to, and None a
    settlement recorded without the member (`report_settled_reading`).
    """

    subject: ReportSubject
    report_revision: int
    content_revision: str
    location: ReportLocation
    mode: ReportMode | None = None


@dataclass(frozen=True)
class ReportHandoff:
    """The receipt one finished transaction leaves behind.

    `receipt` names the transaction; the pull request, the revision, and the
    commit beside it say which publication that was. Whether a pending
    transaction is the one that finished is
    `report_replay_guards.finished_this_transaction`'s to say.

    `settled_under` is the workflow label of the issue as the settlement read
    it afresh ahead of its write, which no other record can reconstruct
    afterwards. None is an issue carrying no such label, one nobody could read,
    or a settlement recorded without the member.
    """

    receipt: str
    pr_number: int
    report_revision: int
    source_sha: str
    settled_under: WorkflowLabel | None = None


@dataclass(frozen=True)
class HandedRun:
    """The road a run came down, and what the caller froze for it.

    `requirements_revision` is what the caller snapshotted for the run; empty
    reads the pinned baseline, as `report_minting.report_requirements` says.

    `spends` is the route bookkeeping the handover this report completes owes
    -- the reviewer round it lands on, the bookmarks it closes, and any MARK
    that write is to leave for a tick which can do what it cannot -- frozen by
    the caller as `((field, value), ...)` for the write that settles the report
    to close. `watermarks` is the input this run consumed, in the same shape,
    advanced by the same write or by the park that holds the report owed. Each
    is empty on a road that settles its own.

    `retires` is what the run's own report answers on the caller's road, in the
    same shape, written in the very commit that records the report -- or in the
    park that holds a report owed in its place (`report_delivery.parks_the_debt`)
    -- so a write GitHub never confirmed leaves both or neither. A pair whose
    value is `ABSENT` drops its field in that commit. None of it is written
    onto the record itself.

    `decided_on` is what that road is decided on beyond the report records.
    Another road moving any of it refuses that commit or that park, rather than
    answering a request that is no longer this run's to answer.
    """

    route: WorkflowLabel
    requirements_revision: str = ""
    spends: tuple = ()
    watermarks: tuple = ()
    retires: tuple = ()
    decided_on: frozenset = frozenset()

    def retired_onto(self, staged) -> None:
        """Stage what this run retires on `staged`: each field set as `retires` spells it, or dropped for `ABSENT`."""
        for retired_field, retired in self.retires:
            if retired is ABSENT:
                staged.state_data.pop(retired_field, None)
            else:
                staged.set(retired_field, retired)
