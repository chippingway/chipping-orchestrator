# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Code and raw HTML a developer reply's block quotes hold, as the reply fence reader steps over its lines.

A quoted line whose content opens a fence starts code in the quote, and every
line after it set behind as many quote markers, through a run of the same
character at least as long alone behind them, is that code: never a paragraph
a later line could continue lazily. A line behind fewer markers ends the
innermost quotes, and the fence with them, since code continues no block quote
lazily.

A quoted line whose content opens a raw HTML block, such as a comment, holds
no paragraph either, nor does any line after it set behind as many quote
markers through the block's end condition, which may be met on its opening
line. A line behind fewer markers ends the block with the quotes.

A quoted line set four columns past its markers, with no paragraph in its
quote to continue, is indented code: it leaves no paragraph either.
"""
from __future__ import annotations

import re

from orchestrator.workflow.engine import markdown_html_blocks

_QUOTE_RE = re.compile(" {0,3}>")

# One quote marker, with the space after it that belongs to it.
_MARKER_RE = re.compile(" {0,3}> ?")

# Every quote marker a line opens on. Possessive: the space after a marker is
# the marker's, so nothing tried again could match.
_MARKERS = r"(?: {0,3}> ?)++"
_MARKERS_RE = re.compile(_MARKERS)

# A quoted fence opening: a backtick run may not have a backtick after it on the line.
_OPENING_RE = re.compile(rf"(?P<markers>{_MARKERS}) {{0,3}}(?P<run>`{{3,}}(?!.*`)|~{{3,}})")

# A run alone behind a fence's markers, which closes a fence of its character no longer than it.
_CLOSING_RE = re.compile(r" {0,3}(?P<run>`{3,}|~{3,})[ \t\r]*\Z")

# Quoted indented code, four columns past the last quote marker: blank there, a line leaves no paragraph either.
_INDENTED_CODE_RE = re.compile(rf"{_MARKERS} {{4}}")


class QuotedFences:
    """The fence or raw HTML block a block quote holds open, and quoted indented code, read one line at a time."""

    def __init__(self) -> None:
        self._run = ""
        # The end condition of the raw HTML block a quote holds open, if any.
        self._html_end: re.Pattern[str] | None = None
        # How many quote markers the open fence or raw HTML block sits behind.
        self._depth = 0

    def holds(self, line: str, column: int, *, paragraph: bool) -> bool:
        """Whether `line`, read from `column`, is quoted code or raw HTML: a fence's line, a block's, or indented code.

        `paragraph` says a paragraph in the line's quote runs into it, which
        a line indented four columns continues rather than opening code, and
        which every HTML block but the seventh kind interrupts
        (`markdown_html_blocks.end_condition`).
        """
        inside = _behind_markers(line, column, self._depth)
        if inside is not None and (self._run or self._html_end is not None):
            self._read_inside(line, inside)
            return True
        self._run = ""
        self._html_end = None
        if _QUOTE_RE.match(line, column) is None:
            return False
        opening = _OPENING_RE.match(line, column)
        if opening is not None:
            self._run = opening.group("run")
            self._depth = opening.group("markers").count(">")
            return True
        return self._opens_html(line, column, paragraph=paragraph) or (
            not paragraph and _INDENTED_CODE_RE.match(line, column) is not None
        )

    def _read_inside(self, line: str, inside: int) -> None:
        """Read a line of the open fence or raw HTML block, from its content at `inside`, closing the block it ends."""
        if self._run:
            closing = _CLOSING_RE.match(line, inside)
            if closing is not None and closing.group("run").startswith(self._run):
                self._run = ""
        elif self._html_end is not None and self._html_end.search(line[inside:]):
            self._html_end = None

    def _opens_html(self, line: str, column: int, *, paragraph: bool) -> bool:
        """Whether the quoted `line` opens raw HTML behind its markers, held open unless it ends on that line."""
        markers = _MARKERS_RE.match(line, column)
        if markers is None:
            return False
        ending = markdown_html_blocks.end_condition(line, markers.end(), paragraph=paragraph)
        if ending is None:
            return False
        self._html_end = None if ending.search(line, markers.end()) else ending
        self._depth = markers.group().count(">")
        return True


def _behind_markers(line: str, column: int, depth: int) -> int | None:
    """Where `line`'s content starts behind `depth` quote markers from `column`, or None behind fewer."""
    for _ in range(depth):
        marker = _MARKER_RE.match(line, column)
        if marker is None:
            return None
        column = marker.end()
    return column
