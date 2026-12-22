# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The shapes of pytest's lines that both its run structure and its sections read, and what a traceback says.

Where each line of a check's output stands is read by
`review_findings_pytest_regions` and `review_findings_pytest_runs`, and the
sections pytest printed by `review_findings_pytest`; both read the lines here
-- a line opening a section (`SECTION_RE`), the statistics closing a run
(`STATS_RE`), the line saying pytest could not load a conftest
(`LOADING_RE`), and what ends a section's text (`HELD_UNTIL_RE`) -- and what
a traceback's lines say: the exception it shows, and whether the error pytest
gives for it opens on that (`says`). Inside a section a line of underscores
and blanks alone parts a traceback's frames, titling nothing, and a line of
equals signs, a heading inside or not, opens the summary.

A section's exception is the one its last traceback shows (`exception`): the
one below the last line saying another exception was raised handling the one
above, or from it, or the section's only one. In Python's own form, as
`--tb=native` prints a traceback and as pytest prints an exception group --
several fixture finalizers failing, say -- in any mode, its exception is the
first line at the margin below the traceback's last header: for a group, the
margin its rail sets, past which each exception it holds stands further in.
Its message may run on below that in lines of any shape, marked ones too. Any
other traceback marks the exception it shows with `E`: an assertion's
explanation, a diff hint, or a syntax error's source sets its lines out
further than the exception, and a chained exception marks each exception in
turn, the last the one raised; so its exception is the first line set out
least in its last run of marked lines.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from itertools import compress, count, groupby

# A line that opens a section: a title, a rule titling what pytest captured
# below its traceback, or a line of equals signs -- a heading, where it titles
# anything. pytest pads each to its terminal's width -- one too long for it
# set off by a character each side, wider still -- and a title, or a rule's,
# says more than its padding, a CRLF line's carriage return no word of it;
# and a line of equals signs alone, titling anything or nothing.
HEADING = r"(?P<equals>=+)(?: (?P<heading>.+?) =+)?"
SECTION_RE = re.compile(
    r"[ \t]*(?P<line>_+ (?=.*[^_ \t\r]).+ _+|(?P<rule>-+ (?=.*[^- \t\r]).+ -+)"
    rf"|{HEADING})[ \t\r]*",
)

# The line of statistics closing a run, a heading or, with `-q`, not, each
# count naming its outcome in a word or more -- `1 subtests passed` too.
_COUNT = r"\d+ \w+(?: \w+)*"
STATS_RE = re.compile(
    rf"[ \t]*(?:=+ )?(?:no tests ran|{_COUNT}(?:, {_COUNT})*) in \d+\.\d+s(?: \([\d:]+\))?(?: =+)?[ \t\r]*",
)

# What may make up a blank, a CRLF line's carriage return included.
BLANKS = " \t\r"

# What pytest prints failing before it runs any test, for a conftest it could
# not load: its traceback below the line saying so.
LOADING_RE = re.compile(r"ImportError while loading conftest '(?P<subject>.+)'\.")

# What ends the text a section holds: a line opening another, or a line of
# statistics closing its run.
HELD_UNTIL_RE = re.compile(f"{SECTION_RE.pattern}|{STATS_RE.pattern}")

# A line a section marks with `E`, how far it sets out what it says, and what
# it says -- nothing, on a line marked blank. `--showlocals` prints each local
# below the traceback as its name padded to ten, ` = `, and its value, so the
# line of a local named `E` is no marked line.
MARKED_RE = re.compile(r"(?P<margin>[ \t]*)E(?! {10}= )(?:(?P<indent>[ \t]+)(?P<error>.*?))?[ \t\r]*")

# The header of a traceback in Python's own form, which `--tb=native` prints
# with no line marked, as pytest prints an exception group in any mode: the
# exception stands on the first line at the margin below the last such header
# -- for a group, the margin its rail sets, `| ` where its header has `+ `,
# below which each exception it holds is set further in, a traceback of its own.
NATIVE_HEADER_RE = re.compile(
    r"(?P<rail>[ \t]*(?:\+ )?)(?:Exception Group )?Traceback \(most recent call last\):[ \t\r]*",
)
_GROUP_HEADER_RAIL = "+"
_GROUP_RAIL = "|"

# The line parting one exception's traceback from that of the next, raised
# handling it or from it, in Python's own form and in pytest's alike.
CHAINED_RE = re.compile(
    r"[ \t]*(?:During handling of the above exception, another exception occurred"
    r"|The above exception was the direct cause of the following exception):[ \t\r]*",
)

# What pytest's message for an exception drops that Python's own traceback
# keeps: a rewritten assertion's name. And what it gives for an exception
# group holding one exception: that exception's repr and the group's name,
# where the traceback shows the group holding one.
_ASSERTION = "AssertionError: "
_SINGLE_RE = re.compile(r".+ \[single exception in (?P<group>[\w.]+)\]")
_HOLDING_ONE = "(1 sub-exception)"


def exception(lines: Sequence[str]) -> str:
    """The exception the last traceback among a section's `lines` shows; "" for none.

    Its last traceback runs below the last line saying another exception
    followed, or from the section's top: one in Python's own form ends on its
    exception (`_native`), its message running on below in lines of any
    shape, marked ones too; any other marks it (`_marked`).
    """
    chained = compress(count(1), map(CHAINED_RE.fullmatch, lines))
    last = lines[max(chained, default=0):]
    native = any(map(NATIVE_HEADER_RE.fullmatch, last))
    return _native(last) if native else _marked(last)


def says(raised: str, shown: str) -> bool:
    """Whether the error `shown`, as pytest gives it on a summary line or a line traceback, opens on `raised`.

    `raised` is the exception a traceback shows. pytest gives a rewritten
    assertion without the `AssertionError: ` Python's own form keeps,
    and an exception group holding one exception by that exception's repr
    and the group's name -- which a group's own traceback shows as the
    group, and a `--tb=line` section holds as given.
    """
    single = _SINGLE_RE.fullmatch(shown)
    named = raised.startswith(shown) or raised.removeprefix(_ASSERTION).startswith(shown)
    if named or single is None:
        return bool(shown) and named
    return raised.startswith(f"{single['group']}: ") and raised.endswith(_HOLDING_ONE)


def past(line: str, margin: str | None) -> str:
    """What `line` says past `margin`; "" where no margin is open, or the line stands on another."""
    if margin is None or not line.startswith(margin):
        return ""
    return line[len(margin):]


def rail(header: re.Match[str]) -> str:
    """The margin the exception of the traceback whose `header` matched stands at: a group's rail, or the header's."""
    return header.group("rail").replace(_GROUP_HEADER_RAIL, _GROUP_RAIL)


def _marked(lines: Sequence[str]) -> str:
    """The exception the last run of lines marked `E` among `lines` shows; "" for none."""
    grouped = groupby(map(MARKED_RE.fullmatch, lines), key=bool)
    runs = [list(run) for marking, run in grouped if marking]
    return _least(runs[-1]) if runs else ""


def _native(lines: Sequence[str]) -> str:
    """The exception the last traceback in Python's own form among `lines` ends on; "" for none."""
    raised = ""
    margin: str | None = None
    for line in lines:
        header = NATIVE_HEADER_RE.fullmatch(line)
        if header is not None:
            margin = rail(header)
            continue
        said = past(line, margin)
        if said[:1].strip():
            raised = said.rstrip()
            margin = None
    return raised


def _least(run: Sequence[re.Match[str]]) -> str:
    """The first line set out least of the marked lines `run` that say anything."""
    said = [found for found in run if found.group("error")]
    if not said:
        return ""
    widths = [len(found.group("indent").expandtabs()) for found in said]
    return said[widths.index(min(widths))].group("error")
