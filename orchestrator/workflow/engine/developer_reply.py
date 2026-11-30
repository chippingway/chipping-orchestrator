# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Frame a developer reply on its original lines for reports, notices, and observations.

One pass locates the report markers and checks where an attachment header can be
active. Fenced and indented attachment examples stay public. The public reply
reserves task-snapshot v1 independently of which versions the recorder can decode.

The message is read more strictly than the verdict markers beside it. A report
block encloses free prose, so its marker lines are uppercase and whole-line as
the prompts spell them, and the outcome is the ONLY use of them: every line
opening on `REPORT:` must be the outcome's own -- the READY/END pair around the
report, or the single VERIFIED line -- outside any code block, and the outcome
must end the message. A marker quoted earlier, a second block, a report whose
own text opens a line on the prefix, a marker line that may render as code, or
a question written after the outcome leaves the message MALFORMED rather than
letting one reading win. So does an `ACK:` line the `messages` reader would
accept, so a caller that asks this reader first never takes one reply as both
an acknowledgement and a report.

A marker line may render as code when it sits four columns in or behind a tab,
where it can be an indented code block, or where `report_fences` finds a code
fence may enclose it.

A VERIFIED location is a `github.com` pull request URL, optionally anchored at
one of its conversation comments, and its revision a lowercase SHA-256 digest.
Parsing establishes their shape, not their truth.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from orchestrator.observability.analytics.observations import attachments
from orchestrator.workflow.engine import (
    messages as _messages,
    report_fences,
    report_outcome_models as _models,
    review_findings_fences as _markdown,
)

_MARKER_LINE = re.compile(rf"^[ \t]*{re.escape(_models._REPORT_MARKER_PREFIX)}[^\n]*?(?=\r?\n|\Z)", re.MULTILINE)

# What a message may end on past its outcome without writing anything after
# it: spaces, tabs, and line breaks. A no-break space, like any other
# character, is text Markdown shows.
_TRAILING_BLANKS = " \t\r\n"

# Four columns in, or behind a tab, a marker line may be an indented code
# block, so only a shallower indentation is the outcome's own.
_MARKER_INDENT = " {0,3}"

_SNAPSHOT_V1 = ("task-snapshot", "1")
_ATTACHMENT_LINE_RE = re.compile(rf"^{_MARKER_INDENT}ANALYTICS:{attachments.HEADER_FIELDS}", re.MULTILINE)

_READY_LINE_RE = re.compile(
    rf"{_MARKER_INDENT}{re.escape(_models._REPORT_READY_MARKER)}[ \t]*",
)

_END_LINE_RE = re.compile(
    rf"{_MARKER_INDENT}{re.escape(_models._REPORT_END_MARKER)}[ \t]*",
)

# A report within its block: from the start of the first line with anything on
# it besides spaces and tabs to the end of the last such line.
_REPORT_SPAN_RE = re.compile(
    r"^[ \t]*[^ \t\r\n](?:[\s\S]*[^ \t\r\n])?[^\r\n]*", re.MULTILINE,
)

# GitHub numbers pull requests and comments with signed 64-bit integers, so no
# real id is wider than nineteen digits. The bound also keeps an absurdly long
# one MALFORMED instead of past the length `int` converts from a string.
_GITHUB_ID = r"[1-9][0-9]{0,18}"

_VERIFIED_LINE_RE = re.compile(
    rf"{_MARKER_INDENT}{re.escape(_models._REPORT_VERIFIED_MARKER)}[ \t]+"
    r"https://github\.com/(?P<slug>[A-Za-z0-9-]+/[A-Za-z0-9._-]+)"
    rf"/pull/(?P<pull>{_GITHUB_ID})(?:#issuecomment-(?P<comment>{_GITHUB_ID}))?"
    rf"[ \t]+{re.escape(_models._REVISION_PREFIX)}(?P<revision>[0-9a-f]{{64}})"
    r"[ \t]*",
)


@dataclass(frozen=True)
class Marker:
    """One use of the report prefix, with its position in the public text."""

    written: re.Match[str]
    public_start: int
    in_markdown_fence: bool
    possibly_fenced: bool

    @property
    def public_end(self) -> int:
        return self.public_start + len(self.written.group())


@dataclass(frozen=True)
class ReplyFrame:
    """Public text and the original syntax that governs its publication and observation."""

    public_text: str
    markers: tuple[Marker, ...]
    attachment: attachments.AttachmentLines
    trailing_snapshot: bool

    def public_report(self) -> _models.PublicReport:
        """Pair the text the stage receives with the outcome checked on this framing."""
        return _models.PublicReport(self.public_text, self.outcome(), self.trailing_snapshot)

    def outcome(self) -> _models._ReportOutcome:
        """Check the original framing and take the publishable body from the public text."""
        if not self.markers:
            return _models._ReportRefusal.NO_MARKER
        outcome = self._closing_outcome()
        if outcome is None or _messages._drift_ack_reason(self.public_text) is not None:
            return _models._ReportRefusal.MALFORMED
        return outcome

    def _closing_outcome(self) -> _models._ReadyReport | _models._VerifiedReport | None:
        """Require the original reply to end on its only outcome, even if a trailing attachment was withheld."""
        last = self.markers[-1]
        trailing = self.attachment.message[last.written.end():]
        if trailing.strip(_TRAILING_BLANKS) or any(marker.possibly_fenced for marker in self.markers):
            return None
        if len(self.markers) == 1:
            return _verified_report(last.written.group())
        if len(self.markers) == 2:
            return self._ready_report(self.markers[0], last)
        return None

    def _ready_report(self, opening: Marker, closing: Marker) -> _models._ReadyReport | None:
        """Keep the public body between READY and END, preserving Markdown indentation and hard line breaks."""
        if _READY_LINE_RE.fullmatch(opening.written.group()) is None:
            return None
        if _END_LINE_RE.fullmatch(closing.written.group()) is None:
            return None
        block = self.public_text[opening.public_end:closing.public_start]
        span = _REPORT_SPAN_RE.search(block)
        return None if span is None else _models._ReadyReport(span.group())


class _PublicLines:
    """Keep public slices and original offsets while walking a single reply."""

    def __init__(self, message: str) -> None:
        self.message = message
        self.attachments: list[re.Match[str]] = []
        self.removed = 0
        self._markers: list[Marker] = []
        self._pieces: list[str] = []
        self._cursor = 0

    def take_attachment(self, line: re.Match[str]) -> bool:
        """Withhold a v1 snapshot. Other kinds need an object payload opener to distinguish them from prose."""
        start = line.start()
        attachment = _ATTACHMENT_LINE_RE.match(self.message, start)
        if attachment is None:
            return False
        header = attachment.group("kind", "version")
        other_kind = header[0] != _SNAPSHOT_V1[0]
        payload_at = attachment.start("payload")
        if other_kind and not self.message.startswith("{", payload_at):
            return False
        self.attachments.append(attachment)
        if header == _SNAPSHOT_V1:
            self._pieces.append(self.message[self._cursor:start])
            self._cursor = min(len(self.message), line.end() + 1)
            self.removed += self._cursor - start
        return True

    def take_marker(self, line: re.Match[str], *, in_markdown_fence: bool, possibly_fenced: bool) -> None:
        marker = _MARKER_LINE.match(self.message, line.start())
        if marker is not None:
            public_start = marker.start() - self.removed
            self._markers.append(Marker(marker, public_start, in_markdown_fence, possibly_fenced))

    def finish(self) -> ReplyFrame:
        self._pieces.append(self.message[self._cursor:])
        unfenced = [marker.written for marker in self._markers if not marker.in_markdown_fence]
        outcome_at = unfenced[0].start() if unfenced else len(self.message)
        attachment = attachments.AttachmentLines(self.message, outcome_at, tuple(self.attachments))
        # The cursor advances only when a v1 line is withheld.
        last_marker_end = unfenced[-1].end() if unfenced else outcome_at
        return ReplyFrame(
            "".join(self._pieces), tuple(self._markers), attachment, self._cursor > last_marker_end,
        )


def frame(message: str) -> ReplyFrame:
    """Use Markdown fences for attachments and possible fences for report markers.

    A dedented attachment header can itself end the list item that held a fence.
    """
    public = _PublicLines(message)
    fences = report_fences.PossibleFences()
    for line, fence_column in _markdown.fence_columns(message):
        possibly_fenced = fences.read_line(line.group(), top_level_after=fence_column == 0)
        if fence_column is None and public.take_attachment(line):
            continue
        public.take_marker(line, in_markdown_fence=fence_column is not None, possibly_fenced=possibly_fenced)
    return public.finish()


def _verified_report(line: str) -> _models._VerifiedReport | None:
    verified = _VERIFIED_LINE_RE.fullmatch(line)
    if verified is None:
        return None
    comment_id = verified.group("comment")
    location = _models._ReportLocation(
        slug=verified.group("slug"),
        pull_number=int(verified.group("pull")),
        comment_id=None if comment_id is None else int(comment_id),
    )
    return _models._VerifiedReport(location, verified.group("revision"))
