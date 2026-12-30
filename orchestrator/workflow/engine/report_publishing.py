# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The two ways a proved transaction finishes, and the one guarded commit that settles it.

A PUBLISH posts the report it carries, scoped by the transaction's receipt. A
VERIFY posts nothing and re-reads the exact location the developer named. Only
a reading that says the report is PRESENT settles anything: one nobody could
take holds the tick, and a definite answer short of it stands the transaction
down, still owed. The settlement is PREPARED ahead of either road and committed
behind it, by `report_settling`. What each outcome means, and why, is in
`docs/state-machine.md#pinned-state` ("The developer-report transaction").
"""
from __future__ import annotations

import logging
from typing import Any

from github.Issue import Issue
from github.PullRequest import PullRequest

from orchestrator.github import (
    comments as _trust,
    developer_reports as _reports,
    labels as _labels,
    pull_request_reports as _pr_reports,
)
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    comments as _comments,
    report_commits as _commits,
    report_evidence as _evidence,
    report_record_state as _record_state,
    report_records as _records,
    report_settling as _settling,
)

log = logging.getLogger("orchestrator.workflow")


def finishes(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    pending: _records.PendingReport,
    pull_request: Any,
) -> bool:
    """Finish a proved transaction the way its own mode says it finishes.

    True holds the tick. The settlement is prepared first, once for both roads,
    and refused there nothing is posted or re-read: the tick is held where its
    state is withheld (`ReportCommit.withholds`), and carries on where it is
    not. A comment too full for the settlement is reported at ERROR
    (`report_settling.prepares`), since it is an operator's to know about.

    A road that leaves the transaction owed asks `ReportCommit.withholds` once
    more before it answers, and holds the tick where that keeps its state
    withheld; anywhere else the road's own answer stands.
    """
    commit = _commits.ReportCommit(gh, issue, state)
    if not _settling.prepares(commit, pending):
        return state.withheld
    if pending.mode is _records.ReportMode.PUBLISH:
        holds = publishes_the_report(gh, issue, state, pending, pull_request)
    else:
        holds = verifies_the_report(gh, issue, state, pending)
    if not _record_state.carries_pending_report(state):
        return holds
    return commit.withholds() or holds


def publishes_the_report(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    pending: _records.PendingReport,
    pull_request: Any,
) -> bool:
    """Post the report this transaction carries, and settle it if it lands.

    True holds the tick. A reading nobody could take holds it, and so does a
    report on the thread whose comment id nobody could read, since a location
    with no comment id is the pull request's description. Every OTHER reading
    short of PRESENT stands down.

    A report the published format refuses is held and reported loudly rather
    than retried quietly: the record's own reader holds a text to bounds at
    least as tight, so none it admitted should reach this.
    """
    try:
        lookup = _publish_developer_report(
            gh, pull_request, state, _reports.DeveloperReport(
                pr_number=pending.subject.pr_number,
                source_sha=pending.subject.source_sha,
                requirements_revision=pending.subject.requirements_revision,
                report_revision=pending.report_revision,
                receipt=pending.receipt,
                text=pending.report,
            ),
        )
    except _reports.ReportRefusedError:
        log.exception(
            "issue=#%d records a developer report this format will not "
            "publish; holding the tick", issue.number,
        )
        return True
    if lookup.presence is not _pr_reports.ReportPresence.PRESENT:
        return _refuses_the_reading(
            lookup.presence,
            "issue=#%d cannot settle developer report revision %d on PR #%d "
            "(%s)",
            issue.number, pending.report_revision,
            pending.subject.pr_number, lookup.presence.value,
        )
    posted = lookup.landed_id
    if posted is None:
        log.warning(
            "issue=#%d published developer report revision %d on PR #%d and "
            "could not read the comment it landed as; holding the tick",
            issue.number, pending.report_revision, pending.subject.pr_number,
        )
        return True
    return settles(gh, issue, state, pending, _records.CurrentReport(
        subject=pending.subject,
        report_revision=pending.report_revision,
        content_revision=_reports.content_digest(pending.report),
        location=_pr_reports.ReportLocation(
            pr_number=pending.subject.pr_number, comment_id=posted,
        ),
        mode=_records.ReportMode.PUBLISH,
    ))


def _publish_developer_report(
    gh: GitHubClient, pr: PullRequest, state: PinnedState, report: _reports.DeveloperReport,
) -> _pr_reports.ReportLookup:
    """Publish one developer report onto `pr` and offer its comment id to the ledger.

    Offered whenever the reading shows the report on the thread with an id it
    could read, not only after the post that made it: a post whose response was
    lost hands back no id, so a retry offers the one it finds an earlier
    attempt landed as. Whether the ledger keeps it is
    `comments._track_orchestrator_comment`'s to say. Offered on `state`
    only: the write is the caller's.

    The marker is not appended here: the report's own rendering carries it
    (`developer_reports`).
    """
    lookup = gh.publish_developer_report(pr, report)
    posted_id = lookup.landed_id
    if lookup.presence is _pr_reports.ReportPresence.PRESENT and posted_id is not None:
        _comments._track_orchestrator_comment(state, posted_id)
    return lookup


def verifies_the_report(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    pending: _records.PendingReport,
) -> bool:
    """Re-read the report this transaction asserts, and settle it if it holds.

    The developer's assertion proves nothing on its own, so the location is
    read afresh and held to the revision claimed and to an author this
    deployment trusts. A read nobody could take, the author's included, holds
    the tick. A report that is gone, changed, or untrusted stands down, so a
    human repairing it lets a later tick settle it with no developer run.
    """
    lookup = gh.reread_report_location(
        pending.location, content_sha256=pending.content_revision,
    )
    if lookup.presence is not _pr_reports.ReportPresence.PRESENT:
        return _refuses_the_reading(
            lookup.presence,
            "issue=#%d cannot verify the developer report at %s (%s)",
            issue.number, pending.location, lookup.presence.value,
        )
    trusted = _trusts_the_author(lookup.found)
    if trusted is None:
        log.warning(
            "issue=#%d could not read who wrote the developer report at %s; "
            "holding the tick", issue.number, pending.location,
        )
        return True
    if not trusted:
        log.info(
            "issue=#%d names a developer report at %s written by an author "
            "this deployment does not trust; standing down",
            issue.number, pending.location,
        )
        return False
    return settles(gh, issue, state, pending, _records.CurrentReport(
        subject=pending.subject,
        report_revision=pending.report_revision,
        content_revision=pending.content_revision,
        location=pending.location,
        mode=_records.ReportMode.VERIFY,
    ))


def _trusts_the_author(found: Any) -> bool | None:
    """Whether this deployment trusts who wrote the report, or None where the author would not read."""
    try:
        return _trust.is_trusted_author(getattr(found, "user", None))
    except Exception:
        log.exception("the author of a verified developer report would not read")
        return None


def _refuses_the_reading(
    presence: _pr_reports.ReportPresence, refusal: str, *details: Any,
) -> bool:
    """Say whether one reading short of PRESENT stops the tick, and log it.

    `UNCONFIRMED` is a reading nobody could take or a post nothing confirmed, so
    it is warned about and held. Every other presence is a definite answer about
    content a human owns and stands down, logged at INFO: it is ordinary
    progress refused, not a failure.
    """
    if presence is _pr_reports.ReportPresence.UNCONFIRMED:
        log.warning(f"{refusal}; holding the tick", *details)
        return True
    log.info(f"{refusal}; standing down", *details)
    return False


def settles(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    pending: _records.PendingReport,
    current: _records.CurrentReport,
) -> bool:
    """Record one current report and one completed handoff, in one guarded commit.

    True holds the tick. What the commit owns, and which of its refusals hold
    or stand down, is `report_settling.lands`'s.

    The requirements are proved again first, over an issue read afresh, since
    an edit can land inside the post or the re-read. Refused, nothing is
    written and the transaction stays owed; a re-read nobody could take holds
    the tick. The handoff is stamped with that fresh issue's workflow label, or
    with none where it carries none or would not read.
    """
    fresh, edited = _evidence.fresh_issue_reading(gh, issue, state, pending)
    if edited is not None:
        log.info(
            "issue=#%d is not settling developer report revision %d on PR #%d: "
            "%s; leaving it owed",
            issue.number, pending.report_revision, pending.subject.pr_number,
            edited.refusal,
        )
        return edited.holds
    # Read off the issue this owner just re-read, never off the copy in hand,
    # and fail-closed, since the labels are a lazy read.
    try:
        under = _labels.workflow_label(fresh)
    except Exception:
        log.exception(
            "issue=#%d could not read the workflow label its developer report "
            "settled under; recording the settlement without one", issue.number,
        )
        under = None
    return _settling.lands(
        _commits.ReportCommit(gh, issue, state), pending, _records.ReportHandoff(
            receipt=pending.receipt,
            pr_number=pending.subject.pr_number,
            report_revision=pending.report_revision,
            source_sha=pending.subject.source_sha,
            settled_under=under,
        ), current,
    )
