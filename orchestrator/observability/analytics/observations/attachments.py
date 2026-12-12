# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Decode the attachment spans supplied by the workflow on the original developer reply.

The workflow owns the placement and header reserved in public text. HEADER_FIELDS
describes the fields it hands the decoder, ending at LF, CRLF or the end of the
reply. An interior carriage return belongs to the payload.

A reader is asked for a kind (`placed`) and accepts one line of it wholly
before the first report marker. Two lines of one kind are ambiguous even if
they name different versions; a line of each kind may stand in one reply. The
task-snapshot reader also diagnoses kinds no reader is asked for where the
reply contains no task snapshot, never a finding-assessments line, which is
`assessments`'. A current snapshot payload must contain exactly one nonblank
string member named description. Live collection skips replies with no
candidates. A direct read of zero spans reports missing.

All offsets refer to the original reply so redaction can mask credentials crossing
a line boundary or spelled with JSON escapes inside the description.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

PREFIX = "ANALYTICS:"

TASK_SNAPSHOT = "task-snapshot"

TASK_SNAPSHOT_VERSION = 1

FINDING_ASSESSMENTS = "finding-assessments"

FINDING_ASSESSMENTS_VERSION = 1

DESCRIPTION = "description"

# What a prompt asks a description to stay within. The telemetry copy is
# bounded more generously (`bounds.DESCRIPTION_CHARS`), so a description a
# little past the request is kept whole rather than cut.
DESCRIPTION_REQUEST_CHARS = 300

# Bound the work required to decode one JSON payload.
ATTACHMENT_CHARS = 4000

# A finding-assessments line holds an entry per item, so it is bounded more widely.
ASSESSMENTS_CHARS = 16000

# The line a prompt teaches, spelled from the vocabulary it is read by.
TASK_SNAPSHOT_TEMPLATE = (
    f'{PREFIX} {TASK_SNAPSHOT} v{TASK_SNAPSHOT_VERSION} {{"{DESCRIPTION}": "<one or two sentences>"}}'
)

# The fields following the reply's prefix, leaving the line break outside the span.
HEADER_FIELDS = (
    r"[ \t]*(?P<kind>[^ \t\r\n]+)[ \t]+v(?P<version>[0-9]+)[ \t]+"
    r"(?P<payload>[^\n]*?)(?=\r?\n|\Z)"
)

# Where a line sits in a reply: `(start, end)`, its break aside.
_Span = tuple[int, int]

# Attachment lines as the workflow located them.
_Lines = tuple[re.Match[str], ...]

# The header field naming a line's kind.
_KIND = "kind"

# Each kind a reader is asked for, the version it reads, and how long its line may be.
_KINDS = MappingProxyType({
    TASK_SNAPSHOT: (str(TASK_SNAPSHOT_VERSION), ATTACHMENT_CHARS),
    FINDING_ASSESSMENTS: (str(FINDING_ASSESSMENTS_VERSION), ASSESSMENTS_CHARS),
})

# The spelling of one JSON string's contents, its quotes aside.
_STRING = r'(?:[^"\\]|\\.)*'

_WRITTEN = "written"

# The whitespace JSON allows between tokens that a line can hold: a space, a
# tab, and a carriage return, which the line counts as its own.
_BLANK = r"[ \t\r]*"

# One string member, with where its value is written named.
_MEMBER = rf'"{_STRING}"{_BLANK}:{_BLANK}"(?P<{_WRITTEN}>{_STRING})"'

# A payload shaped as one JSON object of that one member.
_ONE_MEMBER_RE = re.compile(
    rf"{_BLANK}\{{{_BLANK}{_MEMBER}{_BLANK}\}}{_BLANK}",
)


class Problem(StrEnum):
    """Why a reply's attachment is no observation."""

    MISSING = "missing"
    MALFORMED = "malformed"
    UNSUPPORTED = "unsupported"
    MISPLACED = "misplaced"
    DUPLICATE = "duplicate"
    OVERSIZED = "oversized"
    # A finding-assessments line where the prompt delivered no finding.
    UNREQUESTED = "unrequested"


@dataclass(frozen=True)
class AttachmentProblem:
    """One problem a reading met, and the `(start, end)` span in the reply of each line it was read off.

    No span is a problem with no line to show: a missing attachment.
    """

    category: Problem
    spans: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class SnapshotReading:
    """What one reply's task snapshot attachment reads as.

    `description` is the one attachment's, as decoded and unbounded, or None
    where the reply carries none that reads; it never carries one beside a
    problem. `found` counts every attachment line in the reply, read or
    refused. `written_at` is the `(start, end)` span of the reply the
    description's JSON string is written in, its quotes aside, beside a
    description and only there.
    """

    description: str | None
    problems: tuple[AttachmentProblem, ...]
    found: int
    written_at: tuple[int, int] | None = None


@dataclass(frozen=True)
class AttachmentLines:
    """Versioned header and payload matches in the original reply, with the first report marker that places them.

    The workflow names that marker: the first its framing leaves unfenced, or,
    in a reply only finding-assessments lines are withheld from, the first
    the report reader takes in its public text. A reply without such a marker
    has its boundary at the end. Redaction needs the whole original message
    because a credential can extend across a span's edge.
    """

    message: str
    outcome_at: int
    lines: tuple[re.Match[str], ...]

    def read_by(self, kind: str) -> _Lines:
        """The lines the reader asked for `kind` reads: that kind's, and the snapshot's each kind none asks for."""
        if kind == TASK_SNAPSHOT:
            others = set(_KINDS) - {kind}
            return tuple(line for line in self.lines if line.group(_KIND) not in others)
        return tuple(line for line in self.lines if line.group(_KIND) == kind)

    def placed(self, kind: str) -> Placed:
        """The one line of `kind` the reader may decode, held to its placement, length, and version; or why none."""
        read = self.read_by(kind)
        if not read:
            return Placed(None, AttachmentProblem(Problem.MISSING), 0)
        own = tuple(line for line in read if line.group(_KIND) == kind)
        lines = own or read
        refused = self._refused(lines, kind)
        if refused is None:
            return Placed(lines[0], None, len(read))
        spans = tuple(candidate.span() for candidate in lines)
        return Placed(None, AttachmentProblem(refused, spans), len(read))

    def _refused(self, lines: _Lines, kind: str) -> Problem | None:
        """Why the one line of `kind` in `lines` is not decoded: placed after the outcome, too long, another version."""
        line = lines[0]
        if len(lines) > 1:
            return Problem.DUPLICATE if line.group(_KIND) == kind else Problem.UNSUPPORTED
        if line.end() > self.outcome_at:
            return Problem.MISPLACED
        version, limit = _KINDS[kind]
        if line.end() - line.start() > limit:
            return Problem.OVERSIZED
        if line.group(_KIND, "version") != (kind, version):
            return Problem.UNSUPPORTED
        return None


@dataclass(frozen=True)
class Placed:
    """What the reader asked for one kind finds: the line it decodes, or the problem; `found` counts what it read."""

    line: re.Match[str] | None
    problem: AttachmentProblem | None
    found: int


def read_task_snapshot(attachment: AttachmentLines) -> SnapshotReading:
    """Decode the candidates located by the workflow, using their original spelling and placement."""
    found = attachment.placed(TASK_SNAPSHOT)
    if found.line is None:
        return SnapshotReading(None, (found.problem,), found.found)
    payload = found.line
    read = _payload_description(payload.group("payload"), payload.start("payload"))
    if isinstance(read, Problem):
        return SnapshotReading(None, (AttachmentProblem(read, (payload.span(),)),), found.found)
    description, written_at = read
    return SnapshotReading(description, (), found.found, written_at)


def _payload_description(payload: str, at: int) -> tuple[str, _Span] | Problem:
    """The snapshot a version-1 payload starting at `at` carries: an object of one non-blank `description`.

    The payload is held to its shape before it is decoded -- one object of one
    string member -- so a key written twice is a second member, refused rather
    than settled as the last of them, and the value's spelling is where the
    reading says the description is written.
    """
    member = _ONE_MEMBER_RE.fullmatch(payload)
    if member is None:
        return Problem.MALFORMED
    try:
        description = json.loads(payload).get(DESCRIPTION)
    except ValueError:
        return Problem.MALFORMED
    if description is None or not description.strip():
        return Problem.MALFORMED
    start, end = member.span(_WRITTEN)
    return description, (at + start, at + end)
