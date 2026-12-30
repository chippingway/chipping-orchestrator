# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read the report outcome a developer reply's own text closes with.

Which replies are read here, and which on the developer reply framing's own
lines, is `developer_reply.read_return`'s to say; that framing shares the marker
lines' spellings.

What a marker line is, where it may stand, and what may not share a message with
an outcome are "The developer report contract in developer prompts" at
`docs/workflow.md#developer-report-contract-in-developer-prompts`. The message
is read more strictly than the verdict markers beside it, because a report block
encloses free prose: the markers in uppercase only, and a message opening a line
on `REPORT:` without holding exactly the one outcome that contract allows is
MALFORMED rather than letting one reading win. So is one with an `ACK:` line the
`messages` reader would accept beside the outcome.
"""
from __future__ import annotations

import re

from orchestrator.workflow.engine import (
    messages as _messages,
    report_fences as _fences,
    report_outcome_models as _models,
)

# What a message may end on past its outcome without writing anything after
# it: spaces, tabs, and line breaks. A no-break space, like any other
# character, is text Markdown shows.
_TRAILING_BLANKS = " \t\r\n"

# A line opening on the prefix, whatever follows it: one of the contract's own
# lines or a near miss of one.
_MARKER_LINE_RE = re.compile(
    rf"^[ \t]*{re.escape(_models._REPORT_MARKER_PREFIX)}[^\r\n]*",
    re.MULTILINE,
)

# Four columns in, or behind a tab, a marker line may be an indented code
# block, so only a shallower indentation is the outcome's own.
_MARKER_INDENT = " {0,3}"

_READY_LINE_RE = re.compile(
    rf"{_MARKER_INDENT}{re.escape(_models._REPORT_READY_MARKER)}[ \t]*",
)

_END_LINE_RE = re.compile(
    rf"{_MARKER_INDENT}{re.escape(_models._REPORT_END_MARKER)}[ \t]*",
)

# A report within its block: from the start of the first line with anything on
# it besides spaces and tabs to the end of the last such line. That first line
# is one behind a line feed, never one behind a lone carriage return.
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


def _parse_report_outcome(last_message: str) -> _models._ReportOutcome:
    """The report outcome a completed run's `last_message` closes with.

    `NO_MARKER` when no line opens on the prefix, so the caller's own readers
    decide what the reply is; `MALFORMED` when one does but the message is not
    exactly one well-formed outcome outside what `report_fences` reads as fenced,
    with nothing after it and no `ACK:` beside it.
    """
    text = (last_message or "").rstrip(_TRAILING_BLANKS)
    markers = tuple(_MARKER_LINE_RE.finditer(text))
    if not markers:
        return _models._ReportRefusal.NO_MARKER
    outcome = _closing_outcome(text, markers)
    if outcome is None or _messages._drift_ack_reason(text) is not None:
        return _models._ReportRefusal.MALFORMED
    return outcome


def _closing_outcome(
    text: str, markers: tuple[re.Match[str], ...],
) -> _models._ReadyReport | _models._VerifiedReport | None:
    """The outcome `markers` form, or None when they form none.

    One marker line can only be the VERIFIED line and two only the READY/END
    pair; either way the last of them has to be the message's last line, and
    none of them may sit where `report_fences` finds a code fence may enclose it.
    """
    if markers[-1].end() != len(text):
        return None
    fenced = _fences._fenced_line_starts(text)
    if any(marker.start() in fenced for marker in markers):
        return None
    if len(markers) == 1:
        return _verified_report(markers[0].group())
    if len(markers) == 2:
        return _ready_report(text, markers[0], markers[1])
    return None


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


def _ready_report(
    text: str, opening: re.Match[str], closing: re.Match[str],
) -> _models._ReadyReport | None:
    """The report between an opening READY and a closing END line.

    Nothing inside the report's span is trimmed: blank lines at either edge
    only frame it, while its whitespace is Markdown -- a first line four
    columns in is a code block. The block opens on the READY line's own break,
    so no report line starts where the block does. An empty block is no
    report: a closing line with nothing above it proves only that the marker
    was written.
    """
    if _READY_LINE_RE.fullmatch(opening.group()) is None:
        return None
    if _END_LINE_RE.fullmatch(closing.group()) is None:
        return None
    block = text[opening.end():closing.start()]
    span = _REPORT_SPAN_RE.search(block)
    return None if span is None else _models._ReadyReport(span.group())
