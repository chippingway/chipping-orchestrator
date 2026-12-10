# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The numbered findings a change request's feedback carries, read as its developer is shown them.

A finding is one item of the feedback's numbered list: a line opening on `1.`,
`2.`, and so on in order, at the very start of the line and outside code, then
the lines below it up to the next item -- or up to a heading or a divider at
the margin, or any line set back there below a blank line or a code block,
where Markdown ends the list, so the notes a review closes on are no part of its last item.
Which lines are code is the caller's Markdown reading (`CodeBlocks`); this
package imports no workflow module. A marker on the line a block opens on,
before its fence, still opens an item. The first numbered line out of order
ends the reading (`out_of_order`), keeping the items above it, as does the
first list marker Markdown reads that is not one asked for (`malformed`): a
number written otherwise, `3)` or `03.`, one set in from the margin but not as
far as the last item's text, which would nest it, or a bullet the list runs
into, which Markdown starts another list on. Feedback holding no item is `unnumbered`, or
`fenced` where a code block holds a line opening on `1.`.
Blank feedback -- an approval's -- holds neither. Only spans are read here.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Protocol

# A line opening a list item, then a space, a tab, or nothing: a bullet at
# the very start, or one to nine ASCII digits -- the only ones Markdown reads
# as a marker -- closing on a dot or a parenthesis, set in by at most three
# spaces, as far as Markdown still reads a marker.
_ITEM_RE = re.compile(r"([-*+]| {0,3}[0-9]{1,9}[.)])(?=\s|\Z)")

# The marker an item numbered so is asked to open on.
_ASKED = "{0}.".format

# What a line set in from the margin opens on.
_MARGIN = " \t"

# What ends a line, as Markdown reads one: an LF, a CRLF, or a lone carriage return.
_BREAK_RE = re.compile(r"\r\n?|\n")

# A heading at the margin -- one to six `#`, then a space, a tab, or
# nothing -- or a divider: three or more of one of `-`, `*`, `_`, alone on the
# line but for spaces and tabs. Markdown ends a list on either even with no
# blank line above it, and reads a divider as no bullet.
_BOUNDARY_RE = re.compile(r"#{1,6}(?=[ \t]|\Z)|([-*_])(?:[ \t]*\1){2,}[ \t]*\Z")

# A line opening on a marker up to its text, where one to four spaces lead
# to it; with more, or none, Markdown starts the text one past the marker.
_LEAD_RE = re.compile(r" *\S+(?: {1,4}(?=\S))?")

# The column a tab moves to the next multiple of, as Markdown counts one.
_TAB_STOP = 4


class _Block(Protocol):
    """A code block as the caller's reader yields it: its first line and one past its last, by number."""

    start: int
    end: int


# The caller's Markdown reading: the code blocks of the feedback's lines, in order.
CodeBlocks = Callable[[Sequence[str]], Iterable[_Block]]


class Category(StrEnum):
    """Why feedback did not read as a numbered list, spelled as its diagnostic is."""

    UNNUMBERED = "unnumbered"
    FENCED = "fenced"
    OUT_OF_ORDER = "out_of_order"
    MALFORMED = "malformed"


@dataclass(frozen=True)
class Problem:
    """One way the feedback did not read; past an item, the line (from 1), the number expected, and any found."""

    category: Category
    line: int | None = None
    expected: int | None = None
    found: int | None = None

    def fields(self) -> dict:
        """The problem as a record carries it, nothing unknown spelled."""
        spelled = asdict(self)
        return {key: known for key, known in spelled.items() if known is not None}


@dataclass(frozen=True)
class FindingsReading:
    """The items that read, as `(start, end)` spans of the feedback in order, and the problems met reading them."""

    spans: tuple[tuple[int, int], ...]
    problems: tuple[Problem, ...]


# The reading of one feedback's findings, taken where it is asked for, as a caller shares it.
FindingsRead = Callable[[], FindingsReading]


def read_findings(feedback: str, code_blocks: CodeBlocks) -> FindingsReading:
    """The numbered findings of `feedback`, whose code `code_blocks` reads, and why any did not read."""
    if not feedback.strip():
        return FindingsReading((), ())
    return _Lines(feedback, code_blocks).read()


class _Lines:
    """The feedback's lines, where each starts, and which its Markdown reading holds as code."""

    def __init__(self, feedback: str, code_blocks: CodeBlocks) -> None:
        self._feedback = feedback
        self._lines = _BREAK_RE.split(feedback)
        # Where each line starts in the feedback, then where the feedback ends.
        breaks = (found.end() for found in _BREAK_RE.finditer(feedback))
        self._starts = (0, *breaks, len(feedback))
        self._held: set[int] = set()
        # The code a block shows, past the line it opens on: a marker there,
        # as in `1. ```text`, opens an item before the fence it holds.
        self._code: set[int] = set()
        for block in code_blocks(self._lines):
            self._held.update(range(block.start, block.end))
            self._code.update(range(block.start + 1, block.end))
        # The list marker each line outside code opens on, by line.
        self._markers = {
            number: marker
            for number, marker in enumerate(map(_marker, self._lines))
            if marker is not None and number not in self._code
        }
        # The column the text of each of those lines starts at.
        self._columns = {
            number: max(
                _LEAD_RE.match(self._lines[number].expandtabs(_TAB_STOP)).end(),
                len(marker) + 1,
            )
            for number, marker in self._markers.items()
        }

    def read(self) -> FindingsReading:
        """The items in order, each up to the next or to where the list ends, and what stopped the reading."""
        opened, stop = self._opened()
        problems = self._stopped_at(stop, len(opened))
        if not (opened or problems):
            # Why feedback holding no item read none: a code block holds its
            # first, or it numbers nothing.
            fenced = "1." in (_marker(self._lines[number]) for number in self._held)
            problems = (Problem(Category.FENCED if fenced else Category.UNNUMBERED),)
        spans = map(self._span, opened, (*opened[1:], stop))
        return FindingsReading(tuple(spans), problems)

    def _opened(self) -> tuple[list[int], int]:
        """Where each item opens, in order, and where reading stops: a marker out of place, or the end.

        Only lines outside code are read (`_stops`).
        """
        opened: list[int] = []
        for number, marker in self._markers.items():
            if marker == _ASKED(len(opened) + 1):
                opened.append(number)
            elif self._stops(opened, number, marker):
                return opened, number
        return opened, len(self._lines)

    def _stops(self, opened: list[int], number: int, marker: str) -> bool:
        """Whether `marker`, opening line `number` but no item, stops the reading of the items `opened`.

        Any number does but one set in as far as the last item's text, which
        opens a list nested in it, or set in with no item above it, which
        reads as none; and so does a bullet the list still runs
        into -- no line since the last item ended it -- which Markdown starts
        another list on.
        """
        written = marker.lstrip()
        if written[0].isdigit():
            column = self._columns[opened[-1]] if opened else 1
            return len(marker) - len(written) < column
        if not opened:
            return False
        since = range(opened[-1] + 1, number + 1)
        return not any(map(self._ends_the_list, since))

    def _stopped_at(self, stop: int, read: int) -> tuple[Problem, ...]:
        """The problem stopping the reading at line `stop` once `read` items read: none past the last line."""
        if stop == len(self._lines):
            return ()
        marker = self._markers[stop]
        numbered = marker.lstrip()[0].isdigit()
        found = int(marker.strip()[:-1]) if numbered else None
        # Only a number written as asked, `4.`, is out of order; `04.`, `4)`,
        # one set in from the margin, and a bullet are malformed.
        asked = marker == _ASKED(found)
        category = Category.OUT_OF_ORDER if asked else Category.MALFORMED
        return (Problem(category, stop + 1, read + 1, found),)

    def _span(self, first: int, bound: int) -> tuple[int, int]:
        """The item opening on line `first`, up to line `bound` or the line ending the list, trailing blanks cut."""
        below = range(first + 1, bound)
        last = next(filter(self._ends_the_list, below), bound)
        start = self._starts[first]
        text = self._feedback[start:self._starts[last]]
        return (start, start + len(text.rstrip()))

    def _ends_the_list(self, number: int) -> bool:
        """Whether line `number`, at the margin, ends the list: a heading, a divider, or a line below blank or code."""
        line = self._lines[number]
        if number in self._code:
            return False
        if not line.strip() or line[0] in _MARGIN:
            return False
        above = number - 1
        boundary = _BOUNDARY_RE.match(line) is not None
        return boundary or above in self._held or not self._lines[above].strip()


def _marker(line: str) -> str | None:
    """The list marker `line` opens on, as written -- `2.`, `02.`, ` 2.`, `2)`, `-` -- or None, a divider's too."""
    opened = _ITEM_RE.match(line)
    if opened is None or _BOUNDARY_RE.match(line):
        return None
    return opened[1]
