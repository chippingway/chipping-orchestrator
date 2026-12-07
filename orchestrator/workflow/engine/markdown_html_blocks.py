# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Raw HTML block boundaries used when locating Markdown code fences.

The start and end conditions follow https://spec.commonmark.org/0.31.2/#html-blocks.
"""
from __future__ import annotations

import re

_AT_TAG = re.compile(" {0,3}(?=<)")
_VERBATIM = r"(?:pre|script|style|textarea)"
_BLOCK_TAG = (
    r"(?:address|article|aside|base|basefont|blockquote|body|caption|center|col|colgroup|dd|details|dialog|dir|"
    r"div|dl|dt|fieldset|figcaption|figure|footer|form|frame|frameset|h[1-6]|head|header|hr|html|iframe|legend|"
    r"li|link|main|menu|menuitem|nav|noframes|ol|optgroup|option|p|param|search|section|summary|table|tbody|td|"
    r"tfoot|th|thead|title|tr|track|ul)"
)
_HTML_CASE = re.ASCII | re.IGNORECASE
_BLANK = re.compile(r"^[ \t]*\r?\Z")
_VERBATIM_END = re.compile(rf"</{_VERBATIM}>", _HTML_CASE)

# CommonMark HTML blocks 1–6 can interrupt a paragraph. The first five have
# explicit terminators that can occur anywhere on a line, including the opener.
_BLOCKS = (
    (re.compile(rf"<{_VERBATIM}(?=[ \t>]|\r?\Z)", _HTML_CASE), _VERBATIM_END),
    (re.compile("<!--"), re.compile("-->")),
    (re.compile(r"<\?"), re.compile(r"\?>")),
    (re.compile("<![A-Za-z]"), re.compile(">")),
    (re.compile(r"<!\[CDATA\["), re.compile(r"\]\]>")),
    (re.compile(rf"</?{_BLOCK_TAG}(?=[ \t>]|/>|\r?\Z)", _HTML_CASE), _BLANK),
)

# The seventh kind starts on a complete, standalone tag outside a paragraph.
_TAG_NAME = r"[a-z][a-z0-9-]*+"
_ATTRIBUTE_VALUE = r"(?:[^ \t\r\n\"'=<>`]+|\"[^\"]*\"|'[^']*')"
_ATTRIBUTE = rf"[ \t]++[a-z_:][a-z0-9_.:-]*+(?:[ \t]*+=[ \t]*+{_ATTRIBUTE_VALUE})?"
_OPEN_TAG = rf"(?!{_VERBATIM}(?=[ \t/>])){_TAG_NAME}(?:{_ATTRIBUTE})*+[ \t]*+/?"
_COMPLETE_TAG = re.compile(rf"<(?:{_OPEN_TAG}|/{_TAG_NAME}[ \t]*+)>[ \t]*\r?\Z", _HTML_CASE)


def end_condition(line: str, column: int, *, paragraph: bool) -> re.Pattern[str] | None:
    """The end condition of the HTML block opening at this content column, if any."""
    margin = _AT_TAG.match(line, column)
    if margin is None:
        return None
    for opening, ending in _BLOCKS:
        if opening.match(line, margin.end()):
            return ending
    if not paragraph and _COMPLETE_TAG.match(line, margin.end()):
        return _BLANK
    return None


class HTMLBlocks:
    """Consume raw lines until the terminator, blank line, or end of the enclosing list item."""

    def __init__(self) -> None:
        self._end: re.Pattern[str] | None = None
        self._indent = ""

    def opens(self, line: str, column: int, *, paragraph: bool) -> bool:
        ending = end_condition(line, column, paragraph=paragraph)
        if ending is None:
            return False
        self._end = None if ending.search(line, column) else ending
        self._indent = " " * column
        return True

    def continues(self, line: str) -> bool:
        if self._end is None:
            return False
        within = line.startswith(self._indent) or not line.strip(" \t\r")
        if not within or self._end.search(line):
            self._end = None
        return within
