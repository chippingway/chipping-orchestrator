# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a developer reply's text lines make of the paragraph above them, as the reply fence reader steps over them.

An underline -- a run of `=` or of `-` -- right below a paragraph in the same
container and block quote ends it as a Setext heading, unless that paragraph so
far is nothing but link reference definitions: Markdown takes those out of the
paragraph, and the underline is then its first text. A definition is a label,
which may run over lines, a colon, a destination that may stand on the next
line, and an optional title on the destination's line or the next, before the
line ends; a title followed by more text leaves the definition without it.

A GFM table opens on a delimiter row -- cells of dashes, each with a colon at
either end or neither, split by pipes, the outer ones optional -- set at most
three spaces in, right below the last line of a paragraph in the same container
and block quote, when that line holds as many cells. Cells split on every pipe
no backslash escapes. Every line after the delimiter row that opens no other
block, in the same container and block quote, is a row: never a paragraph, so a
numbered line below a table opens a list item. A blank line, a line opening
another block, or one ending or opening a list item ends the table, as does a
line in a block quote the table is not in, or out of the one it is in. Quote
depth is not compared.
"""
from __future__ import annotations

import re

_QUOTE_RE = re.compile(" {0,3}>")

# Possessive: the space after a marker is the marker's, so nothing tried again could match.
_QUOTE_MARKERS = r"(?: {0,3}> ?)*+"

# A Setext underline, quoted or not.
_SETEXT_UNDERLINE_RE = re.compile(rf"{_QUOTE_MARKERS} {{0,3}}(?:=+|-+)[ \t]*\r?")

# Where a paragraph line's text starts: past its block quote markers and its indentation.
_TEXT_START_RE = re.compile(rf"{_QUOTE_MARKERS}[ \t]*+")

# A link reference definition's parts, read over a paragraph's lines joined by line feeds.
_LABEL = r"\[(?![ \t\n]*\])(?:[^\\\[\]]|\\.){1,999}\]"
_SPACE = r"[ \t]*+(?:\n[ \t]*+)?"
# A bare destination's character: a backslash escapes any but a space or line feed after it.
_BARE = r"[^ \t-\r()\\]|\\[^ \t-\r]?"
# A parenthesis a bare destination opened closes, or the destination ends with it still open.
_CLOSE = r"(?:\)|(?=[ \t-\r]|\Z))"
# How many parentheses a bare destination may nest inside its outermost pair, as cmark-gfm reads one.
_INNER_PARENTHESES = 31
_DESTINATION = (
    rf"(?:<(?:[^<>\\\n]|\\.)*+>|(?!<)(?:{_BARE}|\("
    + rf"(?:{_BARE}|\(" * _INNER_PARENTHESES
    + rf"(?:{_BARE})*+"
    + rf"{_CLOSE})*+" * _INNER_PARENTHESES
    + rf"{_CLOSE})++)"
)
_TITLE = r"(?:\"(?:[^\"\\]|\\.)*+\"|'(?:[^'\\]|\\.)*+'|\((?:[^()\\]|\\.)*+\))"

# A paragraph made of link reference definitions alone. The title is optional
# so that one followed by more text can be given up, as Markdown gives it up.
_DEFINITIONS_RE = re.compile(
    rf"(?:{_LABEL}:{_SPACE}{_DESTINATION}(?:(?:[ \t]++(?:\n[ \t]*+)?|\n[ \t]*+){_TITLE})?[ \t]*+(?:\n|\Z))+",
    re.DOTALL,
)

# A delimiter cell's dashes, with any colons and spaces around them.
_DELIMITER = r"[ \t]*+:?-++:?[ \t]*+"

# A delimiter row, at most three spaces in from its block quote's content.
_DELIMITER_ROW_RE = re.compile(
    rf"{_QUOTE_MARKERS} {{0,3}}+(?! )\|?{_DELIMITER}(?:\|{_DELIMITER})*+\|?[ \t]*+\r?\Z",
)

# Where a row's first cell starts: past its block quote markers, its spaces, and any leading pipe.
_ROW_START_RE = re.compile(rf"{_QUOTE_MARKERS}[ \t]*+(?:\|[ \t]*+)?")

# A cell: its text, where a backslash escapes a pipe, and the pipe after it, or a pipe alone after an empty one.
_CELL_RE = re.compile(r"(?:\\\||[^|\r\n])++(?:\|[ \t]*+)?|\|[ \t]*+")


class Paragraphs:
    """The paragraph or table a reply's lines stand in, read one line at a time."""

    def __init__(self) -> None:
        # The line read last, from its content column: the header any delimiter row below it needs.
        self._above = ""
        # The text of each line of the open paragraph so far, none while no paragraph is open.
        self._lines: list[str] = []
        # Whether the open table sits in a block quote, or None while no table is open.
        self._quoted: bool | None = None

    def close(self) -> None:
        """End any open paragraph or table, at a line ending or opening a list item."""
        self._lines.clear()
        self._quoted = None

    def follow(self, line: str) -> None:
        """Take `line`, read on in an open paragraph or raw HTML block, as the line above the next one."""
        self._above = line
        if self._lines:
            self._lines.append(_text_of(line, 0))

    def paragraph(self, line: str, column: int, *, text: bool, headed: bool) -> bool:
        """Whether `line`, read from `column`, is paragraph text rather than an underline, a delimiter row, or a row.

        `text` says the line opens no other block, and `headed` that a
        paragraph in its container and block quote runs into it. Any line
        read here but a row ends the table. A quoted line that is not
        `headed` starts a paragraph of its own; one that is not quoted
        continues any open paragraph.
        """
        above = self._above
        self._above = line[column:]
        if headed and _SETEXT_UNDERLINE_RE.fullmatch(line, column):
            return self._underlined(line, column)
        paragraph = self._tabulated(line, column, above, text=text, headed=headed)
        if not paragraph or not (headed or _QUOTE_RE.match(line, column) is None):
            self._lines.clear()
        if paragraph:
            self._lines.append(_text_of(line, column))
        return paragraph

    def _underlined(self, line: str, column: int) -> bool:
        """Whether an underline below the open paragraph is its text: under definitions alone, not a heading's."""
        defined = _DEFINITIONS_RE.fullmatch("\n".join(self._lines)) is not None
        self._lines = [_text_of(line, column)] if defined else []
        self._quoted = None
        return defined

    def _tabulated(self, line: str, column: int, above: str, *, text: bool, headed: bool) -> bool:
        """Whether `line`, below `above`, is paragraph text rather than a table's delimiter row or one of its rows."""
        quoted = _QUOTE_RE.match(line, column) is not None
        if not text or self._quoted != quoted:
            delimited = text and headed and _DELIMITER_ROW_RE.match(line, column) is not None
            opened = delimited and _cells(above) == _cells(line[column:])
            self._quoted = quoted if opened else None
        return text and self._quoted is None


def _text_of(line: str, column: int) -> str:
    """The text of a paragraph line read from `column`: past its block quote markers and indentation."""
    return line[_TEXT_START_RE.match(line, column).end():].rstrip("\r")


def _cells(row: str) -> int:
    """How many cells `row` holds, as GFM splits a table row."""
    start = _ROW_START_RE.match(row).end()
    return len(_CELL_RE.findall(row, start))
