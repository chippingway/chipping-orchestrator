# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The bounded pass a request collector reads a run's stdout in, and the bounds it is held to.

Request collection is one more reading of a stream the run parsers read too, so everything it adds is
bounded, and a bound that stops the scan, or a line that could have been an event and did not decode, is a gap, so a
collection that read less than the whole invocation says so. What each bound holds, and how a native session log's lines
are read, is in the "Bounded scan" paragraph behind `docs/observability.md#usage-parser-orchestratorobservabilityusage`.

The bounds are module defaults rather than knobs, read once per collection by `current_limits`, so a caller shrinks
one here and the next collection is held to it.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from orchestrator.observability.usage import protocol, request_coverage as coverage
from orchestrator.observability.usage.model_names import nested_value

MAX_SCAN_CHARS = 67_108_864  # 64 Mi characters
MAX_LINE_CHARS = 4_194_304  # 4 Mi characters
MAX_EVENTS = 200_000
MAX_TRACKED_STEPS = 20_000
MAX_BRANCHES = 64
MAX_MARKERS = 256
MAX_CHECKPOINTS = 4
MAX_METADATA_CHARS = 128
# A native session log lookup and read: the directories and the directory entries the lookup examines, and the bytes
# of the log the read takes. The lines it reads are held to `MAX_EVENTS`, and one line to `MAX_LINE_CHARS` bytes.
MAX_SESSION_DIRECTORIES = 4_096
MAX_SESSION_ENTRIES = 262_144
MAX_LOG_BYTES = 67_108_864  # 64 MiB

# What a field reads as where the stream named a value this collection refused -- too long to keep, or no string at
# all. No kept value is empty, so it stands apart from a value kept and from none named.
REFUSED = ""
_OBJECT_START = "{"
# A line's one ending, a carriage return and a newline both included where they end it as a pair.
_NEWLINE = "\n"
_CARRIAGE_RETURN = "\r"
_NON_SPACE = re.compile(r"\S")
# What a number literal whose exponent no `Decimal` holds is read as: no number at all, which no reader takes for one.
_UNREADABLE_NUMBER = Decimal("NaN")

PositionedEvent = tuple[int, dict[str, Any]]


@dataclass(frozen=True)
class CollectionLimits:
    """Every bound one collection is held to."""

    scan_chars: int
    line_chars: int
    events: int
    tracked_steps: int
    branches: int
    markers: int
    checkpoints: int
    metadata_chars: int
    session_directories: int
    session_entries: int
    log_bytes: int


@dataclass
class Metadata:
    """Correlation metadata read within its bound and its shape, each refusal counted."""

    limit: int
    oversize: int = 0
    malformed: int = 0

    def text(self, raw: Any) -> str | None:
        if raw is None or raw == "":
            return None
        if not isinstance(raw, str):
            self.malformed += 1
            return None
        if len(raw) <= self.limit:
            return raw
        self.oversize += 1
        return None

    def first_text(
        self,
        payload: dict[str, Any],
        paths: tuple[protocol.ModelPath, ...],
    ) -> str | None:
        """The first string any of `paths` holds, as `text` keeps it; `REFUSED` where every value named was refused.

        A value that is no string is counted and passed over for the next path, as the run parsers pass it over, so a
        string beside it is still read; a string too long to keep is the one the run parsers read, so it ends the
        search refused. None where no path holds anything.
        """
        refused = False
        for path in paths:
            raw = nested_value(payload, path)
            if isinstance(raw, str) and raw:
                return self.text(raw) or REFUSED
            if raw is not None and not isinstance(raw, str):
                self.malformed += 1
                refused = True
        return REFUSED if refused else None


@dataclass
class EventScan:
    """The events one bounded scan kept, each with the stdout line it came from, and what the scan left out."""

    limits: CollectionLimits
    events: list[PositionedEvent] = field(default_factory=list)
    scanned_lines: int = 0
    skipped_lines: int = 0
    gaps: Counter[str] = field(default_factory=Counter)

    def read(self, position: int, raw_line: str) -> bool:
        """Decode one line into the scan; False for an event past the most the scan may keep, which it drops."""
        line = raw_line.strip()
        if not line:
            return True
        decoded = self._decoded(line)
        if decoded and len(self.events) >= self.limits.events:
            return False
        self.scanned_lines += 1
        if decoded:
            self.events.append((position, decoded[0]))
        return True

    def counted(self, raw_line: str) -> dict[str, Any] | None:
        """Decode one native log line a reader hands over, counting it; the event it holds, or None where none.

        Nothing is kept, and a reader holds its byte and line-count bounds itself. The line bound holds the line as
        handed over, short of its one ending, so no padding of carriage returns before that ending escapes it.
        """
        measured = raw_line.removesuffix(_NEWLINE).removesuffix(_CARRIAGE_RETURN)
        if len(measured) > self.limits.line_chars:
            self.oversize()
            return None
        line = raw_line.strip()
        self.scanned_lines += 1
        decoded = self._decoded(line, strict=True)
        return decoded[0] if decoded else None

    def oversize(self) -> None:
        """Count one line a reader found too long to read, as a line this scan skips for its length is counted."""
        self.scanned_lines += 1
        self._skipped(coverage.OVERSIZE_LINES)

    @property
    def unread_lines(self) -> int:
        """How many lines this scan could not read as what they were: cut short, refused, or too long to read."""
        return self.gaps[coverage.MALFORMED_LINES] + self.gaps[coverage.OVERSIZE_LINES]

    def _decoded(self, line: str, *, strict: bool = False) -> list[dict[str, Any]]:
        """The event one line decodes to, or none, with why a line was skipped counted where it is a gap.

        A line decoding to none is a malformed one only where it is shaped like an object, unless the source is `strict`
        about holding objects alone.
        """
        if len(line) > self.limits.line_chars:
            return self._skipped(coverage.OVERSIZE_LINES)
        decoded = decode_event(line)
        if decoded is not None:
            return [decoded]
        malformed = strict or line.startswith(_OBJECT_START)
        return self._skipped(coverage.MALFORMED_LINES if malformed else None)

    def _skipped(self, gap: str | None) -> list[dict[str, Any]]:
        self.skipped_lines += 1
        if gap is not None:
            self.gaps[gap] += 1
        return []


def exact_number(literal: str) -> Decimal:
    """A number literal with a fraction or an exponent, as the `Decimal` it spells; NaN where no `Decimal` holds it."""
    try:
        return Decimal(literal)
    except InvalidOperation:
        return _UNREADABLE_NUMBER


def decode_event(line: str) -> dict[str, Any] | None:
    """The event one line holds, or None where it holds no JSON object or the decoder refuses it."""
    try:
        decoded = json.loads(line, parse_float=exact_number)
    except (ValueError, RecursionError):
        return None
    return decoded if isinstance(decoded, dict) else None


def current_limits() -> CollectionLimits:
    """Read the bounds in force at the moment one collection starts."""
    return CollectionLimits(
        scan_chars=MAX_SCAN_CHARS,
        line_chars=MAX_LINE_CHARS,
        events=MAX_EVENTS,
        tracked_steps=MAX_TRACKED_STEPS,
        branches=MAX_BRANCHES,
        markers=MAX_MARKERS,
        checkpoints=MAX_CHECKPOINTS,
        metadata_chars=MAX_METADATA_CHARS,
        session_directories=MAX_SESSION_DIRECTORIES,
        session_entries=MAX_SESSION_ENTRIES,
        log_bytes=MAX_LOG_BYTES,
    )


def scan_events(stdout: str, limits: CollectionLimits) -> EventScan:
    """Decode `stdout` within `limits`, numbering each event by the stdout line it was printed on."""
    scan = EventScan(limits)
    # Only output the bound leaves unread cuts the scan short, and trailing whitespace past it is nothing to read. The
    # tail is looked at over as many characters again as the scan reads at most; output going on past that is taken
    # to be unread, so a whitespace tail costs no more than the bound however long it is.
    tail_end = limits.scan_chars * 2
    if len(stdout) > tail_end or _NON_SPACE.search(stdout, limits.scan_chars, tail_end):
        scan.gaps[coverage.SCAN_LIMIT] += 1
    for position, raw_line in enumerate(stdout[:limits.scan_chars].splitlines()):
        if not scan.read(position, raw_line):
            scan.gaps[coverage.SCAN_LIMIT] += 1
            break
    return scan
