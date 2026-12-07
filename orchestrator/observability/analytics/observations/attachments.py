# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Decode the attachment spans supplied by the workflow on the original developer reply.

The workflow owns the placement and header reserved in public text. HEADER_FIELDS
describes the fields it hands the decoder, ending at LF, CRLF or the end of the
reply. An interior carriage return belongs to the payload.

The reader accepts one task-snapshot line wholly before the first report marker.
Other kinds can be diagnosed when the reply contains no task snapshot. Two
task-snapshot lines are ambiguous even if they name different versions. A current
payload must contain exactly one nonblank string member named description.
Live collection skips replies with no candidates. A direct read of zero spans
reports missing.

All offsets refer to the original reply so redaction can mask credentials crossing
a line boundary or spelled with JSON escapes inside the description.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import StrEnum

PREFIX = "ANALYTICS:"

TASK_SNAPSHOT = "task-snapshot"

TASK_SNAPSHOT_VERSION = 1

DESCRIPTION = "description"

# What a prompt asks a description to stay within. The telemetry copy is
# bounded more generously (`bounds.DESCRIPTION_CHARS`), so a description a
# little past the request is kept whole rather than cut.
DESCRIPTION_REQUEST_CHARS = 300

# Bound the work required to decode one JSON payload.
ATTACHMENT_CHARS = 4000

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

# The kind and version spelling the one attachment this build reads.
_CURRENT_HEADER = (TASK_SNAPSHOT, str(TASK_SNAPSHOT_VERSION))

# The spelling of one JSON string's contents, its quotes aside.
_STRING = r'(?:[^"\\]|\\.)*'

_WRITTEN = "written"

# The whitespace JSON allows between tokens that a line can hold: a space, a
# tab, and a carriage return, which the line counts as its own.
_BLANK = r"[ \t\r]*"

# One string member, with where its value is written named.
_MEMBER = rf'"{_STRING}"{_BLANK}:{_BLANK}"(?P<{_WRITTEN}>{_STRING})"'

# A payload shaped as one JSON object of that one member.
_ONE_MEMBER_RE = re.compile(rf"{_BLANK}\{{{_BLANK}{_MEMBER}{_BLANK}\}}{_BLANK}")


class Problem(StrEnum):
    """Why a reply's attachment is no observation."""

    MISSING = "missing"
    MALFORMED = "malformed"
    UNSUPPORTED = "unsupported"
    MISPLACED = "misplaced"
    DUPLICATE = "duplicate"
    OVERSIZED = "oversized"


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
    """Versioned header and payload matches in the original reply, with its first unfenced report marker.

    A reply without such a marker has its boundary at the end. Redaction needs the
    whole original message because a credential can extend across a span's edge.
    """

    message: str
    outcome_at: int
    lines: tuple[re.Match[str], ...]

    def snapshot_candidates(self) -> tuple[re.Match[str], ...]:
        """Prefer the requested kind. Other kinds can still explain why a reply supplied no snapshot."""
        snapshots = tuple(
            line for line in self.lines if line.group("kind") == TASK_SNAPSHOT
        )
        return snapshots or self.lines


def read_task_snapshot(attachment: AttachmentLines) -> SnapshotReading:
    """Decode the candidates located by the workflow, using their original spelling and placement."""
    lines = attachment.snapshot_candidates()
    if not lines:
        return SnapshotReading(None, (AttachmentProblem(Problem.MISSING),), 0)
    read = _description(lines, attachment.outcome_at)
    if isinstance(read, Problem):
        spans = tuple(candidate.span() for candidate in lines)
        return SnapshotReading(None, (AttachmentProblem(read, spans),), len(attachment.lines))
    description, written_at = read
    return SnapshotReading(description, (), len(attachment.lines), written_at)


def _description(
    lines: tuple[re.Match[str], ...], outcome_at: int,
) -> tuple[str, _Span] | Problem:
    """Decode one snapshot before the outcome, within the length limit for its whole line."""
    line = lines[0]
    if len(lines) > 1:
        return Problem.DUPLICATE if line.group("kind") == TASK_SNAPSHOT else Problem.UNSUPPORTED
    if line.end() > outcome_at:
        return Problem.MISPLACED
    if line.end() - line.start() > ATTACHMENT_CHARS:
        return Problem.OVERSIZED
    if line.group("kind", "version") != _CURRENT_HEADER:
        return Problem.UNSUPPORTED
    return _payload_description(line.group("payload"), line.start("payload"))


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
