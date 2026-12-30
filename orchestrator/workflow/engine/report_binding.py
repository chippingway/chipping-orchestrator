# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Binding a delivered report to the publication it reached, and publishing it.

The delivery is exchanged for the transaction in ONE write, for the reason
`report_delivery_state.binds_delivered_report` gives, and before anything is
posted, so a process dying in between comes back to a record naming exactly
what it was doing. No report is posted on a binding refused or never confirmed.

Binding and publishing are separate steps: a publication whose post GitHub
refused comes back with the transaction already bound, and a retry binds nothing
and publishes it only where it is about the publication in hand
(`ReportPublication.carries`).

What cannot be bound is never DISCARDED: the delivery stands, so the debt keeps
the handoff withheld. Which refusals are retried, which park, and what the
write is decided on is in `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from github.Issue import Issue

from orchestrator import config
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.workflow.engine import (
    report_commits as _commits,
    report_delivery as _delivery,
    report_delivery_state as _delivery_state,
    report_evidence as _evidence,
    report_locations as _locations,
    report_publishing as _publishing,
    report_record_state as _record_state,
    report_records as _records,
)
from orchestrator.workflow.engine.completion_state import (
    DECIDED_ON as _CAPTURED,
    SourceHold,
    binding_hold,
    escapes_in_full,
)
from orchestrator.workflow.engine.pinned_commit_models import CommitOutcome, CommitRefusal, CommitStatus
from orchestrator.workflow.engine.report_record_room import CommentOverflow
from orchestrator.workflow.engine.report_replay_guards import refuses_the_record

log = logging.getLogger("orchestrator.workflow")

# Why a delivered record cannot be bound when nothing can read it, in the words
# the notice quotes. This owner's own judgement rather than the record owner's,
# since what refused is the read rather than the write.
_UNREADABLE_DELIVERY = "the record of what the run reported cannot be read"

# Why a report on a description cannot be delivered there, in the words the
# notice quotes.
_NEEDED_DESCRIPTION = (
    "it is the pull request's own description, which carries no reference "
    "closing this issue and no line naming the session that wrote the branch "
    "-- and this orchestrator rewrites no description, since GitHub offers no "
    "way to write one that cannot overwrite an edit saved a moment earlier; "
    "add those two lines to it yourself before you reply"
)

# What a binding writes: the delivery it drops and the transaction it records
# in its place, decided on every report record -- the delivery it exchanges,
# the transaction it replaces, and the settled report whose room it is measured
# beside -- on the captured completion a delivery may have been handed off
# from, and on the pinned fields the publication it is bound to is resolved
# from (`ReportWrite.on_the_publication`).
_BINDING = _commits.ReportWrite(
    owned=frozenset((_records.DELIVERED_REPORT, _records.PENDING_REPORT)),
).deciding_on(*_CAPTURED)

# Why a report handed off from a captured completion cannot be bound to a
# publication of anything but the commit it was captured over, and why none
# is bound beside a captured completion nobody can read, which may be the one
# a report was handed off from.
_ANOTHER_SOURCE = (
    "it was captured from a run that reported on another commit or branch "
    "than the one this publication carries"
)

_UNREADABLE_CAPTURE = (
    "the captured completion recorded beside it cannot be read, so whether "
    "the report was captured over this commit cannot be told"
)

_UNBINDABLE_PARK = (
    "{mentions} this issue's code is published on PR #{pr}, and the developer "
    "report recorded for it cannot be bound to that publication: {detail}. "
    "Nothing was discarded -- the report is still on the pinned comment under "
    "`developer_report_delivery`, and the branch and the pull request stand "
    "exactly as they are. The work is held here rather than handed to review, "
    "because a reviewer sent to this pull request would be reading an "
    "implementation whose report nothing on it carries. Reply and the "
    "orchestrator resumes the session, which can write the report again as "
    "the report text itself, and that report is the one that gets published."
)


@dataclass(frozen=True)
class ReportPublication:
    """Where a delivered report's code landed, as the caller proved it.

    The pull request travels as the object `binds_and_publishes` posts onto,
    since a second reading of it can differ. `describes_the_issue` is the
    caller's fresh reading of its DESCRIPTION -- whether it closes this issue
    and names the session -- which decides the one report this workflow
    cannot both keep and manage: one verified on that same body.
    """

    pull_request: Any
    repo_slug: str
    branch: str
    commit: str
    describes_the_issue: bool = True

    @property
    def number(self) -> int:
        """The pull request this publication reached, or 0, which binds no record, where the object names none."""
        return getattr(self.pull_request, "number", 0) or 0

    def carries(self, pending: _records.PendingReport) -> bool:
        """Whether an outstanding transaction is about this publication.

        Every member of the subject the publication settles, each a way the
        two can be different work. Not the requirements revision, which
        belongs to the run that wrote the report rather than to the
        publication.
        """
        subject = pending.subject
        return (
            subject.pr_number == self.number
            and subject.repo_slug == self.repo_slug
            and subject.branch == self.branch
            and subject.source_sha == self.commit
        )


def binds_and_publishes(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    published: ReportPublication,
) -> None:
    """Bind the report this issue delivered to this publication, and publish it.

    With no delivery standing, a transaction an earlier call bound may still be
    owed, so publishing is asked all the same. No report goes out over a
    delivery this call did not bind, since the binding is what the publication
    is made on.
    """
    if _delivery_state.carries_delivered_report(state) and not binds_the_delivery(
        gh, issue, state, published,
    ):
        return
    _publishes_what_is_owed(gh, issue, state, published)


def binds_the_delivery(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    published: ReportPublication,
) -> bool:
    """Turn the report a run delivered into the transaction it goes out as; True where it landed.

    Nothing is dropped on a refusal. A comment with no room for the transaction,
    one that moved or would not read, and a binding never confirmed are left to
    the next tick, parking nothing; every other refusal is `_parks_the_debt`'s
    to announce with the record intact, for a human to answer.

    Which commit it binds to is the caller's to prove first, and False is a
    binding it may not publish on.
    """
    commit = _commits.ReportCommit(gh, issue, state)
    delivered = _delivery_state.read_delivered_report(state)
    if delivered is None:
        log.error(
            "issue=#%d records a developer report this build cannot read; "
            "holding its publication for a human", issue.number,
        )
        _parks_the_debt(commit, published, _UNREADABLE_DELIVERY)
        return False
    held = _held_whatever_the_room(issue, state, delivered, published)
    if held:
        _parks_the_debt(commit, published, held)
        return False
    # What no comment's room changes is asked here, of the delivery alone: that
    # it is the report the comment carries, bound to the requirements it froze,
    # into a transaction some comment could hold. The room of THIS comment is
    # asked at the commit (`_lands_the_binding`).
    alone = _pinned_state.PinnedState(state_data={
        _records.DELIVERED_REPORT: state.get(_records.DELIVERED_REPORT),
    })
    refusal = _delivery_state.binds_delivered_report(
        alone, delivered, _records.ReportSubject(
            repo_slug=published.repo_slug,
            pr_number=published.number,
            branch=published.branch,
            source_sha=published.commit,
            requirements_revision=delivered.requirements_revision,
        ),
    ) or _lands_the_binding(commit, alone, delivered)
    if refusal == _delivery_state.CROWDED_COMMENT:
        log.error(
            "issue=#%d cannot bind developer report revision %d to PR #%s "
            "without writing a pinned comment past what GitHub accepts; "
            "leaving the report recorded and the work unhanded-on",
            issue.number, delivered.report_revision, published.number,
        )
    elif refusal:
        log.error(
            "issue=#%d cannot bind developer report revision %d to the pull "
            "request its code reached (%s); holding for a human",
            issue.number, delivered.report_revision, refusal,
        )
        _parks_the_debt(commit, published, refusal)
    return refusal == ""


def _held_whatever_the_room(
    issue: Issue,
    state: _pinned_state.PinnedState,
    delivered: _records.DeliveredReport,
    published: ReportPublication,
) -> str:
    """Why `delivered` may never be bound to `published`, in the words the park quotes; "" where nothing holds it.

    A verification on the very description this publication needs, a report
    handed off from a captured completion of another branch or commit than
    the one `published` carries, and a captured completion beside it nobody
    can read are refusals no comment's room changes.
    """
    if _locations.costs_the_description(
        delivered, published.number, published.describes_the_issue,
    ):
        log.error(
            "issue=#%d verified its developer report on the description of PR "
            "#%s, which this implementation needs for its closing reference "
            "and attribution; holding for a human",
            issue.number, published.number,
        )
        return _NEEDED_DESCRIPTION
    hold = binding_hold(state, delivered.receipt, published.branch, published.commit)
    if hold is not None:
        log.error(
            "issue=#%d cannot hold developer report revision %d to the commit a captured run "
            "reported on (%s) for PR #%s; holding for a human",
            issue.number, delivered.report_revision, hold.value, published.number,
        )
        return _UNREADABLE_CAPTURE if hold is SourceHold.DAMAGED else _ANOTHER_SOURCE
    return ""


def _lands_the_binding(
    commit: _commits.ReportCommit,
    bound: _pinned_state.PinnedState,
    delivered: _records.DeliveredReport,
) -> str | None:
    """Land over the tick's state the exchange `bound` made of the delivery alone; "" where it landed.

    The room is asked of the very candidate the commit sends, by the
    transaction's own writer; a candidate the comment cannot hold at all is
    the crowded comment too. A report a
    captured completion was handed off as is measured with every terminator
    escaped, as its capture and transfer were (`completion_state.escapes_in_full`),
    so it is never bound only because its terminators would go out unescaped. None is the
    commit's own answer -- logged here, and nothing for a human: a later tick
    settles it from what the comment then carries. Any other answer is what
    stopped it.
    """
    pending = _record_state.read_pending_report(bound)
    staged = commit.staging()
    _delivery_state.clear_delivered_report(staged)
    staged.set(_records.PENDING_REPORT, bound.get(_records.PENDING_REPORT))
    landed = commit.lands(staged, _BINDING.on_the_publication().admitting(
        lambda fresh: _record_state.stage_pending_report(
            fresh, pending, escaped_in_full=escapes_in_full(fresh, pending.receipt),
        ),
    ))
    if isinstance(landed, CommentOverflow) or (
        isinstance(landed, CommitOutcome) and landed.refusal is CommitRefusal.OVERFLOW
    ):
        return _delivery_state.CROWDED_COMMENT
    if not isinstance(landed, CommitOutcome):
        return _delivery_state.UNBINDABLE_RECORD
    if landed.status is CommitStatus.COMMITTED:
        return ""
    log.error(
        "issue=#%d did not land the binding of developer report revision %d "
        "(%s); posting nothing, for a later tick to settle from what the "
        "comment carries", commit.issue.number, delivered.report_revision,
        (landed.refusal or landed.status).value,
    )
    return None


def _parks_the_debt(
    commit: _commits.ReportCommit,
    published: ReportPublication,
    detail: str,
) -> None:
    """Hold a published implementation whose report cannot be delivered.

    Worded here because on this road the work is already out, and the notice
    says so, and that nothing of the report was thrown away either. Taken
    through the guarded commit, so the park lands beside whatever another road
    wrote since the tick read the comment -- and decided on the publication as
    well as on the report records: a comment the park's preparation finds pointed at another
    pull request or receipt gets no notice and no park. It is decided on the
    captured completion beside the delivery too, which a refusal of the
    capture's own was judged against: one a human has repaired or rewritten
    by then gets neither.
    """
    _delivery.parks_the_debt(
        commit, commit.staging(), _UNBINDABLE_PARK.format(
            mentions=config.HITL_MENTIONS,
            pr=published.number,
            detail=detail,
        ),
        parking=_delivery.PARKING.on_the_publication().deciding_on(*_CAPTURED),
    )


def _publishes_what_is_owed(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    published: ReportPublication,
) -> None:
    """Publish the transaction THIS publication owes, if it owes one.

    Read back off the pinned state, so a transaction bound by an earlier tick
    reads exactly as one bound a line ago, and held to this publication: one
    naming another pull request, branch or commit is the reconciliation's to
    prove. Posted onto the pull request the caller read, the publication it
    proved taken on its word.

    Two things are asked first. The settled pair beside it, as the
    reconciliation asks it (`report_replay_guards.refuses_the_record`): a
    settlement writes over that pair, so a record it refuses is left owed for the
    reconciliation to park. And the REQUIREMENTS, over the issue read afresh --
    the one term the caller cannot vouch for, since an edit during the run or
    the push leaves the report answering requirements the issue no longer has;
    it is left owed for the drift resume, and a re-read that failed likewise.
    That re-read is long enough for somebody to edit the comment, so a
    refusal there asks the comment once more (`ReportCommit.withholds`).
    """
    pending = _record_state.read_pending_report(state)
    if pending is None or not published.carries(pending):
        return
    refused = refuses_the_record(state, pending)
    if refused:
        log.error(
            "issue=#%d is not publishing developer report revision %d onto "
            "PR #%s: %s; leaving it owed for the reconciliation to hold",
            issue.number, pending.report_revision,
            pending.subject.pr_number, refused,
        )
        return
    edited = _evidence.fresh_requirements_verdict(gh, issue, state, pending)
    if edited is not None:
        log.info(
            "issue=#%d is not publishing developer report revision %d onto "
            "PR #%s: %s; leaving it owed",
            issue.number, pending.report_revision,
            published.number, edited.refusal,
        )
        _commits.ReportCommit(gh, issue, state).withholds()
        return
    _publishing.finishes(gh, issue, state, pending, published.pull_request)
