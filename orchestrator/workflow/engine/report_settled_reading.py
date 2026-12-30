# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Reading a settled developer report again, where the settlement recorded it.

A settled record says what the pull request carried once; only a fresh reading
of the exact location says it still does: the content, the header a
publication of ours went out under, and who wrote it, each held to the road
the settlement says it took. Why the road decides what a digest proves is in
`docs/state-machine.md#pinned-state` ("Pinned state"). Nothing here posts or
writes.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from orchestrator.github import (
    comments as _trust,
    developer_reports as _reports,
    pull_request_reports as _pr_reports,
)
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    report_publishing as _publishing,
    report_records as _records,
    report_settlement_state as _settlement,
)

log = logging.getLogger("orchestrator.workflow")

# The readings that found something at a settled location, whether or not it
# still hashes: only these are worth judging, and every other is the answer.
_READ_PRESENCES = frozenset((
    _pr_reports.ReportPresence.PRESENT, _pr_reports.ReportPresence.CHANGED,
))


def still_carries(
    gh: GitHubClient, state: PinnedState, current: _records.CurrentReport,
) -> _pr_reports.ReportPresence:
    """Whether the report a settlement recorded still reads where it settled.

    Held to the road that settled it (`_settled_as`). A VERIFIED location has to
    hash to the digest still, under an author this deployment trusts. A
    PUBLISHED report has to re-render there, ours (`_wrote_it_ourselves`), with
    the text digest and whole header the settlement recorded
    (`_settled_rendering`). So a comment cut down to its bare text is CHANGED
    there, and so is a rewrite that keeps the words while claiming another
    publication; nothing is recognized by a capped ledger of posted ids.
    UNCONFIRMED is a reading nobody could take, of the content or of who wrote it.
    """
    return _reading(gh, state, current).presence


def carried_text(
    gh: GitHubClient, state: PinnedState, current: _records.CurrentReport,
) -> tuple[_pr_reports.ReportPresence, str]:
    """The reading `still_carries` takes, and the complete report it found.

    The text is the settled revision's own. A publication's words are out of the
    very parse whose header the reading proved, never a later read of the
    comment, which could carry the same words under another header. A
    verified location's are its whole body, since that is what its digest was
    taken over. Either is held to the recorded digest once more before it is
    handed over: a reading that could not say which words it proved is
    CHANGED, and one whose words would not read is UNCONFIRMED. The text is ""
    on every answer but PRESENT.
    """
    reading = _reading(gh, state, current)
    if reading.presence is not _pr_reports.ReportPresence.PRESENT:
        return reading.presence, ""
    text = reading.rendered
    if _settled_as(current) is _records.ReportMode.VERIFY:
        try:
            text = getattr(reading.found, "body", None)
        except Exception:
            log.exception("the text of a settled developer report would not read")
            return _pr_reports.ReportPresence.UNCONFIRMED, ""
    if (
        not isinstance(text, str)
        or _reports.content_digest(text) != current.content_revision
    ):
        return _pr_reports.ReportPresence.CHANGED, ""
    return reading.presence, text


@dataclass(frozen=True)
class _Reading:
    """One settled reading: its answer, what it was read off, and its words.

    `rendered` is the text a PUBLISHED location proved, taken from the parse
    its header and digest were held to. None on the verified road, whose text
    is the location's whole body, and wherever nothing was proved.
    """

    presence: _pr_reports.ReportPresence
    found: Any = None
    rendered: str | None = None


def _reading(
    gh: GitHubClient, state: PinnedState, current: _records.CurrentReport,
) -> _Reading:
    """One settled reading, and what it found where it found anything."""
    lookup = gh.reread_report_location(
        current.location, content_sha256=current.content_revision,
    )
    if lookup.presence not in _READ_PRESENCES:
        return _Reading(lookup.presence)
    rendered = None
    if _settled_as(current) is _records.ReportMode.VERIFY:
        authored = _publishing._trusts_the_author(lookup.found)
        carried = lookup.presence is _pr_reports.ReportPresence.PRESENT
    else:
        authored = _wrote_it_ourselves(gh, lookup.found)
        # The parse reads the comment's body again, and on a lazily completed
        # GitHub object that read is a request of its own: one that fails is
        # a reading nobody could take, not a report that left.
        try:
            rendered = _settled_rendering(lookup.found, state, current)
        except Exception:
            log.exception("a published developer report would not read again")
            return _Reading(_pr_reports.ReportPresence.UNCONFIRMED, lookup.found)
        carried = rendered is not None
    if not carried or authored is False:
        return _Reading(_pr_reports.ReportPresence.CHANGED, lookup.found)
    if authored is None:
        return _Reading(_pr_reports.ReportPresence.UNCONFIRMED, lookup.found)
    return _Reading(_pr_reports.ReportPresence.PRESENT, lookup.found, rendered)


def _settled_as(current: _records.CurrentReport) -> _records.ReportMode:
    """The road a settled report is re-read by, recorded or not.

    A publication only ever lands as a comment, so an unrecorded road is read
    off the location: a description was verified, and a comment is held to the
    rendering -- which a comment that was verified fails, closed.
    """
    if current.mode is not None:
        return current.mode
    if current.location.comment_id is None:
        return _records.ReportMode.VERIFY
    return _records.ReportMode.PUBLISH


def _settled_rendering(
    found: Any, state: PinnedState, current: _records.CurrentReport,
) -> str | None:
    """The words a published location carries as the report that settled, or None.

    A comment, re-rendering exactly as a report, whose header and text digest
    are the settlement's own; its text is returned from that same parse, so
    the words and the header proved are one reading. Who wrote it is
    `_wrote_it_ourselves`'s question.
    """
    if current.location.comment_id is None:
        return None
    published = _reports.developer_report_from_comment(found, bot_login=None)
    settled = published is not None and (
        published.pr_number,
        published.source_sha,
        published.requirements_revision,
        published.report_revision,
        published.receipt,
        _reports.content_digest(published.text),
    ) == (
        current.subject.pr_number,
        current.subject.source_sha,
        current.subject.requirements_revision,
        current.report_revision,
        getattr(_settlement.read_handoff(state), "receipt", None),
        current.content_revision,
    )
    return published.text if settled else None


def _wrote_it_ourselves(gh: GitHubClient, found: Any) -> bool | None:
    """Whether a published report is still this orchestrator's, or None unread.

    Ours by the login the client posts under, not by the allowlist: a
    deployment that lists its humans there need not list its own bot. A client
    with no login of its own has only the trust rule to hold an author to.
    None is an author nobody could read, which is not a stranger's.
    """
    bot_login = gh.bot_login
    if bot_login is None:
        return _publishing._trusts_the_author(found)
    try:
        return _trust.authored_by_us(found, bot_login=bot_login)
    except Exception:
        log.exception("the author of a published developer report would not read")
        return None
