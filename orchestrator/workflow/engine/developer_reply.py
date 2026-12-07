# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Frame a developer reply on its original lines for reports, notices, and observations.

One pass locates the report markers and checks where an attachment header can be
active. Fenced and indented attachment examples stay public. The public reply
reserves task-snapshot v1 independently of which versions the recorder can decode.

A reply this framing withholds nothing from is published as the backend read it
and its outcome read by `report_markers`, whose grammar a reply with a withheld
snapshot is held to on its original lines here: a marker line may render as code
where it sits four columns in or behind a tab, or where `report_fences` finds a
code fence may enclose it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from orchestrator.observability.analytics.observations import attachments
from orchestrator.workflow.engine import (
    messages as _messages,
    report_fences,
    report_markers as _markers,
    report_outcome_models as _models,
    review_findings_fences as _markdown,
)

# A marker's line, up to its line break or, on the reply's last line, the spaces, tabs, and line breaks ending it.
_MARKER_LINE = re.compile(
    rf"^[ \t]*{re.escape(_models._REPORT_MARKER_PREFIX)}[^\n]*?(?=\r?\n|[ \t\r\n]*\Z)", re.MULTILINE,
)

_TRAILING_BLANKS = _markers._TRAILING_BLANKS

# A carriage return with no line feed after it: a line break of its own, as Markdown reads one.
_LONE_CARRIAGE_RETURN_RE = re.compile(r"\r(?!\n)")

_SNAPSHOT_V1 = ("task-snapshot", "1")
# Read from a line's start in the original reply, so a payload keeps any lone carriage return inside it.
_ATTACHMENT_LINE_RE = re.compile(rf"{_markers._MARKER_INDENT}ANALYTICS:{attachments.HEADER_FIELDS}")

# The CRLF or LF ending a payload, if the reply goes on past it.
_PAYLOAD_BREAK_RE = re.compile(r"\r?\n?")

# A CRLF pair or a lone carriage return: one line feed, as universal newlines read either.
_UNIVERSAL_BREAK_RE = re.compile(r"\r\n?")

# A report within its block: from the start of the first line with anything on
# it besides spaces and tabs to the end of the last such line. A line starts
# after any line break, a lone carriage return included.
_REPORT_SPAN_RE = re.compile(
    r"(?<![^\r\n])[ \t]*[^ \t\r\n](?:[\s\S]*[^ \t\r\n])?[^\r\n]*",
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

    @property
    def fenced(self) -> bool:
        """Whether the reply's Markdown reading or its possible fences may enclose this marker."""
        return self.in_markdown_fence or self.possibly_fenced


@dataclass(frozen=True)
class ReplyFrame:
    """Public text and the original syntax that governs its publication and observation."""

    public_text: str
    markers: tuple[Marker, ...]
    attachment: attachments.AttachmentLines
    trailing_snapshot: bool

    @property
    def withheld(self) -> bool:
        """Whether the public text leaves out a snapshot the original holds."""
        return len(self.public_text) != len(self.attachment.message)

    def public_report(self, *, universal_newlines: bool = False) -> _models.PublicReport:
        """Pair the text the stage receives with the outcome checked on this framing.

        With `universal_newlines`, the text and any READY body read each CRLF
        pair and lone carriage return as a line feed, as the backend's own
        `last_message` does, and an `ACK:` line is read in that text.
        """
        text = self.public_text
        if universal_newlines:
            text = _UNIVERSAL_BREAK_RE.sub("\n", text)
        outcome = self.outcome(text)
        if universal_newlines and isinstance(outcome, _models._ReadyReport):
            outcome = _models._ReadyReport(_UNIVERSAL_BREAK_RE.sub("\n", outcome.report))
        return _models.PublicReport(text, outcome, self.trailing_snapshot)

    def outcome(self, received: str | None = None) -> _models._ReportOutcome:
        """Check the original framing and take the publishable body from the public text.

        An `ACK:` line beside the outcome is read in `received`, the text the
        stage receives, which is the public text unless given.
        """
        if not self.markers:
            return _models._ReportRefusal.NO_MARKER
        outcome = self._closing_outcome()
        received = self.public_text if received is None else received
        if outcome is None or _messages._drift_ack_reason(received) is not None:
            return _models._ReportRefusal.MALFORMED
        return outcome

    def _closing_outcome(self) -> _models._ReadyReport | _models._VerifiedReport | None:
        """Require the original reply to end on its only outcome, even if a trailing attachment was withheld."""
        last = self.markers[-1]
        trailing = self.attachment.message[last.written.end():]
        if trailing.strip(_TRAILING_BLANKS) or any(marker.fenced for marker in self.markers):
            return None
        if len(self.markers) == 1:
            return _markers._verified_report(last.written.group())
        if len(self.markers) == 2:
            return self._ready_report(self.markers[0], last)
        return None

    def _ready_report(self, opening: Marker, closing: Marker) -> _models._ReadyReport | None:
        """Keep the public body between READY and END, preserving Markdown indentation and hard line breaks."""
        if _markers._READY_LINE_RE.fullmatch(opening.written.group()) is None:
            return None
        if _markers._END_LINE_RE.fullmatch(closing.written.group()) is None:
            return None
        block = self.public_text[opening.public_end:closing.public_start]
        span = _REPORT_SPAN_RE.search(block)
        return None if span is None else _models._ReadyReport(span.group())


class _PublicLines:
    """Keep public slices and original offsets while walking a single reply."""

    def __init__(self, message: str) -> None:
        self.message = message
        # The reply with each lone carriage return read as the line break Markdown takes it for, offsets unchanged.
        self.lines = _LONE_CARRIAGE_RETURN_RE.sub("\n", message)
        self.attachments: list[re.Match[str]] = []
        self.removed = 0
        self._markers: list[Marker] = []
        self._pieces: list[str] = []
        self._cursor = 0

    def withheld(self, line: re.Match[str]) -> bool:
        """Whether `line` starts inside a withheld snapshot, past a lone carriage return its payload holds."""
        return line.start() < self._cursor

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
            self._cursor = _PAYLOAD_BREAK_RE.match(self.message, attachment.end()).end()
            self.removed += self._cursor - start
        return True

    def take_marker(self, line: re.Match[str], *, in_markdown_fence: bool, possibly_fenced: bool) -> None:
        marker = _MARKER_LINE.match(self.lines, line.start())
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
    Lines end at LF, CRLF, or a lone carriage return, as Markdown's do, while a
    snapshot's payload runs on to its line feed.
    """
    public = _PublicLines(message)
    fences = report_fences.PossibleFences()
    for line, fence_column in _markdown.fence_columns(public.lines):
        possibly_fenced = fences.read_line(line.group(), top_level_after=fence_column == 0)
        if public.withheld(line) or (fence_column is None and public.take_attachment(line)):
            continue
        public.take_marker(line, in_markdown_fence=fence_column is not None, possibly_fenced=possibly_fenced)
    return public.finish()


def read_return(
    last_message: str, original: str | None,
) -> tuple[_models.PublicReport, attachments.AttachmentLines]:
    """Frame a backend's reply on the lines it wrote, the public report spelled as its `last_message` is.

    A backend that reads its reply with universal newlines keeps the text as
    written beside it, so a snapshot payload keeps any lone carriage return
    inside it; the public report then reads its line breaks the same way, so
    the stage's readers see the lines they would see in `last_message`. An
    original that is not `last_message` so read is not consulted. A reply this
    framing withholds nothing from is `last_message` itself, its outcome read
    by `report_markers`.
    """
    if original is None or _UNIVERSAL_BREAK_RE.sub("\n", original) != last_message:
        original = None
    framed = frame(last_message if original is None else original)
    if not framed.withheld:
        return _models.PublicReport(last_message, _markers._parse_report_outcome(last_message)), framed.attachment
    return framed.public_report(universal_newlines=original is not None), framed.attachment
