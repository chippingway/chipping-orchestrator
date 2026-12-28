# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Finding and posting evidence comments once, and the developer reports among them.

`find_once` and `publish_once` are the one road a developer report and a
verification artifact are both published by; what tells either apart on a
thread is `pull_request_evidence`'s. The client operations for reports are
here beside them, and those for artifacts are `pull_request_verification`'s.

Every reading answers one of four ways, and only one of them licenses a post.
PRESENT is the expected evidence where it was looked for. ABSENT is a place that
was read and holds no such evidence. CHANGED is an identity something else now
occupies: our receipt on a comment that is not the evidence it names, or a
location whose content moved off the revision somebody verified. UNCONFIRMED
is every reading nobody could take -- including a post whose response never
came back, since GitHub may well hold that comment and only a later read can
say.

A post is made only on ABSENT, which is what keeps publication idempotent and
append-only: a retry finds what an earlier attempt landed instead of repeating
it, a comment once posted is never edited, and the description is never written
at all. The requests themselves sit behind small client methods, so the shared
in-memory double answers them while inheriting everything decided here.
"""
from __future__ import annotations

import enum
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from github.IssueComment import IssueComment
from github.PullRequest import PullRequest

from orchestrator.github import developer_reports as _reports, pull_request_evidence as _pr_evidence

log = logging.getLogger("orchestrator.github")


class ReportPresence(enum.Enum):
    """Whether a report is where it was looked for, and how sure that is."""

    PRESENT = "present"
    ABSENT = "absent"
    CHANGED = "changed"
    UNCONFIRMED = "unconfirmed"


@dataclass(frozen=True)
class ReportLookup:
    """One reading: its presence, what it was read off, and that thing's id.

    `found` is the comment -- or, for a description, the pull request -- that
    answered PRESENT or CHANGED, so a caller can ask who wrote it before
    trusting it. Every other answer found nothing to hand over.

    `landed_id` is resolved here, ONCE, when the reading is taken, rather than
    answered afresh to whoever asks. That is what makes it part of the reading
    instead of a question two callers can get different answers to: the id is
    a member of an object GitHub handed back, so on a worker that has not
    completed it the read is a request -- and a request can fail once and
    succeed the next time it is made. Read twice on the publication road, the
    ledger of this orchestrator's own comments would be written from one
    answer and the settled report's location from the other, so a report
    recorded as published would sit at a comment nothing recorded posting --
    and the drift hash and every feedback scan would read its own text back as
    a human's.

    None is every answer but a usable identity, and callers owe them all the
    same thing. A reading that found nothing names no comment; so does one
    whose id would not read. And a caller holding a DESCRIPTION reading has a
    pull request here rather than a comment, so the identity it finds is not a
    comment id at all -- which is why only the conversation road asks.
    """

    presence: ReportPresence
    found: Any = None
    landed_id: int | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        """Resolve the identity of what was found, at the moment it was found.

        Guarded, because `found` is an object GitHub handed back: on a worker
        that has not completed it this is a request, and every caller of this
        reading runs inside a dispatch guard where one that raised would leave
        by an exception rather than by an answer -- out of the tick entirely.
        """
        try:
            identity = getattr(self.found, "id", None)
        except Exception:
            log.warning(
                "could not read the id of what a developer-report reading found",
                exc_info=True,
            )
            identity = None
        if isinstance(identity, bool) or not isinstance(identity, int):
            identity = None
        object.__setattr__(self, "landed_id", identity)


@dataclass(frozen=True)
class ReportLocation:
    """Where a report sits: one conversation comment, or the description.

    Exact in both halves. A comment id alone names a comment anywhere in the
    repository, so the pull request is part of the location, and a comment
    that is not on that pull request's own conversation is not there.
    """

    pr_number: int
    comment_id: int | None = None


class GitHubPullRequestReports:
    """GitHubClient operations for the developer reports a pull request carries."""

    def find_developer_report(
        self, pr: PullRequest, report: _reports.DeveloperReport,
    ) -> ReportLookup:
        """Whether `report` is already on this pull request's conversation, as `find_once` answers.

        PRESENT needs a comment of ours carrying exactly the rendering. A
        report that would not fit in one comment is therefore UNCONFIRMED here,
        even on a thread that holds nothing.
        """
        return find_once(
            pr,
            _pr_evidence.report_comment(report, bot_login=self.bot_login),
            read=self._report_thread,
        )

    def publish_developer_report(
        self, pr: PullRequest, report: _reports.DeveloperReport,
    ) -> ReportLookup:
        """Post `report` onto this pull request once, as `publish_once` does.

        Rendered before the thread is read, so a report that would not fit in
        one comment is `ReportRefusedError` before any request, as one naming
        another pull request is.
        """
        body = _reports.render_developer_report(report)
        return publish_once(
            pr,
            _pr_evidence.report_comment(report, bot_login=self.bot_login),
            read=self._report_thread,
            render=lambda: body,
            post=self._post_report,
        )

    def reread_report_location(
        self, location: ReportLocation, *, content_sha256: str,
    ) -> ReportLookup:
        """Whether `location` still holds exactly the content revision named.

        Fetched afresh rather than read off an object a caller already holds,
        since what is proved is the content NOW: a human editing a report after
        it was verified moves it off that revision. Whether whoever wrote what
        was found may be trusted is the caller's question, so the comment or
        pull request is handed back with the answer.
        """
        try:
            found, body = self._location_content(location)
        except Exception:
            log.warning(
                "could not reread the developer report at %s", location,
                exc_info=True,
            )
            return ReportLookup(ReportPresence.UNCONFIRMED)
        return _report_at(found, body, content_sha256)

    def _location_content(self, location: ReportLocation) -> tuple[Any, str | None]:
        """What sits at `location` now and its body, or `(None, None)` for nothing."""
        pull_request = self._fetch_report_pull(location.pr_number)
        if location.comment_id is None:
            return pull_request, pull_request.body
        found = next(
            (
                posted for posted in self._report_thread(pull_request)
                if posted.id == location.comment_id
            ),
            None,
        )
        return found, getattr(found, "body", None)

    def _fetch_report_pull(self, pr_number: int) -> PullRequest:
        """One pull request, fetched from GitHub rather than from memory."""
        return self.repo.get_pull(pr_number)

    def _report_thread(self, pr: PullRequest) -> list[IssueComment]:
        """Every conversation comment on one pull request, read in full."""
        return list(pr.get_issue_comments())

    def _post_report(self, pr: PullRequest, body: str) -> IssueComment:
        """Append one conversation comment to one pull request."""
        return pr.create_issue_comment(body)


def find_once(
    pr: PullRequest,
    evidence: _pr_evidence.EvidenceComment,
    *,
    read: Callable[[PullRequest], Iterable[Any]],
) -> ReportLookup:
    """Whether `evidence` is already on the conversation `read` answers for this pull request.

    `evidence.refused` before any request when it names another pull request:
    the comment says which one it is about, so on another thread it is about
    somewhere else, and found there a retry would take it as having landed
    where it belongs.

    Scoped by the receipt, so what a retry finds is its own transaction's
    comment and never later evidence on the same commit. The evidence is
    PRESENT wherever it stands among our comments under the receipt. Where there
    are some and none is the evidence, the answer is CHANGED with the first of
    them, which a caller holds on rather than posts past, since a second comment
    under one receipt would leave two claims to one transaction.

    Ours is decided against `evidence.bot_login`: a copy anybody else pasted,
    or one with no author, is not ours, so it is not there. With no login there
    is nothing to compare, and any comment under the receipt counts as ours.

    UNCONFIRMED is a thread nobody could read, one where that comparison raised
    as it read an author, or evidence that could not be compared with it: an
    author is a request on a worker that has not completed it, and one that
    raised decides nothing about a comment.
    """
    if pr.number != evidence.pr_number:
        raise evidence.refused(
            f"a {evidence.kind} for PR #{evidence.pr_number} "
            f"cannot go onto PR #{pr.number}",
        )
    try:
        claimants, landed = evidence.on_thread(read(pr))
    except Exception:
        log.warning(
            "could not read PR #%s, or who wrote what is on it, for %s",
            evidence.pr_number, evidence.named, exc_info=True,
        )
        return ReportLookup(ReportPresence.UNCONFIRMED)
    if landed is not None:
        return ReportLookup(ReportPresence.PRESENT, landed)
    if claimants:
        return ReportLookup(ReportPresence.CHANGED, claimants[0])
    return ReportLookup(ReportPresence.ABSENT)


def publish_once(
    pr: PullRequest,
    evidence: _pr_evidence.EvidenceComment,
    *,
    read: Callable[[PullRequest], Iterable[Any]],
    render: Callable[[], str],
    post: Callable[[PullRequest, str], IssueComment],
) -> ReportLookup:
    """Post `evidence` onto this pull request once, and say where it stands.

    The thread is read as `find_once` reads it, and only ABSENT is posted onto;
    every other reading is handed back as it came. `render` is asked for the
    body only then, and what it raises leaves here before the post.

    A post that raised is UNCONFIRMED whatever raised it: a timeout after
    GitHub accepted the comment and a refusal before it did look alike from
    here, and the next call's read tells them apart.
    """
    lookup = find_once(pr, evidence, read=read)
    if lookup.presence is not ReportPresence.ABSENT:
        return lookup
    body = render()
    try:
        posted = post(pr, body)
    except Exception:
        log.warning(
            "could not confirm %s on PR #%s",
            evidence.named, evidence.pr_number, exc_info=True,
        )
        return ReportLookup(ReportPresence.UNCONFIRMED)
    return ReportLookup(ReportPresence.PRESENT, posted)


def _report_at(found: Any, body: str | None, content_sha256: str) -> ReportLookup:
    """What one reread location holds against the revision somebody verified.

    A location holding nothing -- gone, or blank -- is ABSENT rather than a
    revision that happens to differ: nothing is there to have been edited.
    """
    if found is None or not isinstance(body, str) or not body.strip():
        return ReportLookup(ReportPresence.ABSENT)
    if _reports.content_digest(body) == content_sha256:
        return ReportLookup(ReportPresence.PRESENT, found)
    return ReportLookup(ReportPresence.CHANGED, found)
