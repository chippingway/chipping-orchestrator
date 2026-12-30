# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which lines of an agent's Markdown message a code fence may enclose.

Asked so that a marker line Markdown shows as code is not read as the outcome.
The answer is reached without a Markdown parser, and errs towards fenced: a
fence can open at the top level or behind the markers of the list items its line
opens. Developer replies supply the Markdown boundaries for known top-level
fences. A possible fence otherwise closes only at its opening column and stays
open to the end of the message past a line that may have ended its list item.
A blockquote's fence needs no reading: every line inside one opens on `>`,
and no marker line does.

A line of an opening's shape is taken to open a fence even where Markdown reads
it otherwise: as raw HTML, say, or, behind an ordered marker, as the paragraph
above going on. The run read as closing that fence may then open one of
Markdown's, whose lines read as unfenced here.

`report_prose` asks the same question of a pull request's description, where a
quoted fence IS code that matters, so the reading takes blockquote markers among
the list markers on request. A fence still closes only behind the very markers
it opened behind, so a quoted run inside an unquoted fence closes nothing.

That reading errs towards code, which is the wrong way to err for a reader that
must not take a tag quoted as code for a tag. `definite_fences` is for that
one: closed fences alone, held to the checks it names.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

_LINE_RE = re.compile(r"^.*$", re.MULTILINE)

# An ordered item may start where the display reader still sees paragraph text,
# and its indented fence could then be a list fence.
_POSSIBLE_ITEM = re.compile(r" {0,3}(?:[-+*]|[0-9]{1,9}[.)])(?:[ \t]|\r?$)")

# What Markdown lets make up a blank line or trail a closing run: spaces, tabs,
# and the carriage return a CRLF line keeps. A no-break space, like any other
# character, is text.
_BLANK_CHARACTERS = " \t\r"

# A line that opens a code fence as Markdown renders one, behind the markers of
# any list items that line opens. A backtick run with another backtick after it
# on the line opens no fence.
_FENCE_OPENING_RE = re.compile(
    r"(?P<prefix>(?:[ \t]*(?:[-+*]|[0-9]{1,9}[.)])(?=[ \t]))*[ \t]*)"
    r"(?P<run>`{3,}(?!.*`)|~{3,}).*",
)

# The same opening behind blockquote markers as well, in any nesting with the
# list markers: `- > ~~~` opens a fence as surely as `~~~` does.
_QUOTED_FENCE_OPENING_RE = re.compile(
    r"(?P<prefix>(?:[ \t]*(?:>|(?:[-+*]|[0-9]{1,9}[.)])(?=[ \t])))*[ \t]*)"
    r"(?P<run>`{3,}(?!.*`)|~{3,}).*",
)

# A list item's content lines stand where the text after its marker does, so
# the lines inside a fence repeat its opening prefix with every marker
# character turned into a space -- and every blockquote marker repeated, since
# a quoted line opens on one however deep in a list it sits.
_LIST_MARKER_CHARACTER_RE = re.compile(r"[^\s>]")


# The markers a line opens on, in any nesting: up to three columns, a
# blockquote or list marker, and the one space that belongs to the marker.
_CONTAINER_PREFIX_RE = re.compile(r"(?: {0,3}(?:>|[-+*]|[0-9]{1,9}[.)]) ?)*")

# As far in from its markers as a fence may open or close: a column more and
# Markdown reads the line as indented code, or as the paragraph above going on.
_AT_MARGIN_RE = re.compile(" {0,3}")

_BLOCKQUOTE_MARKER = ">"

_TAG_OPENER = "<"


@dataclass(frozen=True)
class _OpenFence:
    """The run a code fence opened on, and what each line inside it repeats.

    `continuation` is the indentation a line needs to stay where the fence
    is, or None once a line has lacked it: that line may have ended the list
    item the fence sat in, and the fence with it, so no later line is trusted
    to close the fence.
    """

    run: str
    continuation: str | None

    def after(self, line: str) -> _OpenFence | None:
        """The fence still open after the next line of its contents.

        A line stays where the fence is when it repeats the continuation or is
        blank. It closes the fence only when all it adds is a bare run of the
        fence's own character at least as long as the opening run, at that run's
        column: a run any further in may be the fence's content, since the list
        item the fence sits in can start left of its opening run.
        """
        if self.continuation is None:
            return self
        blank = not line.strip(_BLANK_CHARACTERS)
        if not blank and not line.startswith(self.continuation):
            return _OpenFence(self.run, None)
        closing = line.removeprefix(self.continuation).rstrip(_BLANK_CHARACTERS)
        bare_run = not closing.strip(self.run[0])
        return None if bare_run and closing.startswith(self.run) else self


class PossibleFences:
    """Track lines that may be fenced, using known top-level Markdown boundaries when supplied."""

    def __init__(self, *, quoted: bool = False) -> None:
        self._quoted = quoted
        self._fence: _OpenFence | None = None
        self._top_level = False
        self._possible_item = False
        self._blank = True

    def read_line(self, line: str, *, top_level_after: bool = False) -> bool:
        """Whether a fence may enclose this line, given the top-level fence state after it."""
        fenced = self._top_level or self._fence is not None
        if self._top_level:
            self._top_level = top_level_after
        elif self._fence is None:
            self._open(line, top_level_after)
        else:
            self._fence = self._fence.after(line)
        return fenced

    def _open(self, line: str, top_level_after: bool) -> None:
        """Trust an indented top-level opening only when no list item could contain it."""
        if self._blank and line[:1].strip(_BLANK_CHARACTERS):
            self._possible_item = False
        if _POSSIBLE_ITEM.match(line):
            self._possible_item = True
        self._blank = not line.strip(_BLANK_CHARACTERS)
        self._fence = _fence_opened_by(line, quoted=self._quoted)
        if self._fence is None or not top_level_after:
            return
        if not (self._possible_item and self._fence.continuation):
            self._top_level = True
            self._possible_item = False
            self._fence = None


def _fenced_line_starts(text: str, *, quoted: bool = False) -> frozenset[int]:
    """The offset of every line of `text` that `PossibleFences` reads as one a code fence may enclose.

    A fence never closed runs to the end of the text. `quoted` reads the fences
    a blockquote holds as well, which a reader of marker lines has no use for.
    """
    fences = PossibleFences(quoted=quoted)
    return frozenset(
        line.start() for line in _LINE_RE.finditer(text)
        if fences.read_line(line.group())
    )


def _fence_opened_by(line: str, *, quoted: bool = False) -> _OpenFence | None:
    pattern = _QUOTED_FENCE_OPENING_RE if quoted else _FENCE_OPENING_RE
    opening = pattern.fullmatch(line)
    if opening is None:
        return None
    continuation = _LIST_MARKER_CHARACTER_RE.sub(" ", opening.group("prefix"))
    return _OpenFence(opening.group("run"), continuation)


def definite_fences(text: str) -> Iterator[tuple[int, int]]:
    """Closed fences of `text` that pass stricter checks than `PossibleFences` makes.

    Each from its opening line to its closing one. Opened at the margin of its
    markers, with no line since the last blank one opening on `<` -- an HTML
    block may run to the next blank line, and a fence inside one is text; what
    runs past it, a comment or a `<pre>`, is `report_html_literals`'s to hide -- and
    closed where Markdown closes it, not merely where this owner's stricter
    reading does: a bare run Markdown would have closed on sooner, or a blank
    line that ended the blockquote the fence sat in, leaves what follows
    outside the fence, so such a fence is not offered at all. An ordered marker
    is taken as the module docstring says, so a fence behind one may be none of Markdown's.
    """
    reading = _DefiniteReading()
    for line in _LINE_RE.finditer(text):
        closed = reading.closed_by(line)
        if closed is not None:
            yield closed


class _DefiniteReading:
    """The fence a line-by-line reading stands in, and whether it still passes `definite_fences`'s checks."""

    def __init__(self) -> None:
        self._fence: _OpenFence | None = None
        self._opened_at: int | None = None
        self._raw_html = False

    def closed_by(self, line: re.Match[str]) -> tuple[int, int] | None:
        """The definite fence `line` closes, or None while it closes none."""
        written = line.group()
        if self._fence is None:
            self._opens(line.start(), written)
            return None
        still_open = self._fence.after(written)
        if still_open is not None and self._ends_sooner(written):
            self._opened_at = None
        self._fence = still_open
        if still_open is not None or self._opened_at is None:
            return None
        return self._opened_at, line.end()

    def _opens(self, start: int, written: str) -> None:
        margin = _margin_of(written)
        if not written.strip(_BLANK_CHARACTERS + _BLOCKQUOTE_MARKER):
            self._raw_html = False
        elif written.startswith(_TAG_OPENER, margin):
            self._raw_html = True
        self._fence = _fence_opened_by(written, quoted=True)
        run = getattr(self._fence, "run", _TAG_OPENER)
        certain = not self._raw_html and written.startswith(run, margin)
        self._opened_at = start if certain else None

    def _ends_sooner(self, written: str) -> bool:
        """Whether Markdown may end the open fence on a line this owner reads on past."""
        fence = self._fence
        if not written.strip(_BLANK_CHARACTERS):
            return fence.continuation is None or _BLOCKQUOTE_MARKER in fence.continuation
        bare = written[_margin_of(written):].rstrip(_BLANK_CHARACTERS)
        mark = fence.run[0]
        return bare.startswith(fence.run) and not bare.strip(mark)


def _margin_of(written: str) -> int:
    """Where a line's text may start: past its markers, and up to three columns."""
    unmarked = _CONTAINER_PREFIX_RE.match(written).end()
    return _AT_MARGIN_RE.match(written, unmarked).end()
