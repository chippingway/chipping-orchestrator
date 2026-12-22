# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Where each line of pytest's output stands: its region, whether in what pytest captured, and the run it stands in.

Below a section's traceback, pytest prints what it captured from the test --
its output, its log -- and what a plugin added to its report, each under a
rule of dashes titling it, up to the next line that opens a section. A test
may print anything there, lines of a traceback's or a summary's shape too, so
no line there is read as pytest's own: a section's exception is read from its
traceback alone, and the summary lines from below the short summary's heading
-- or, in output quoting the summary lines alone, from any line nothing
captured holds below no heading and no run's opening: pytest prints a run's
summary lines below their heading alone, so in output holding a run's
headings and none of that one -- a run printed with `-rN` -- a line of their
shape is a traceback's, say an exception's message running on below it. A
run pytest refused before running any test -- a path it could not find, an
argument it could not parse -- has no summary: pytest prints the error
refusing it outside any section, so that error is read from any line standing
outside every section, summary, and capture, wherever it falls among the
check's other runs, and from no other line, a section's traceback being free
to print an exception's message of its shape (`Where.reports`). A test may
print a whole run of pytest's: below a rule, where pytest itself opens a run
only right below a `-q` line of statistics closing its own, a run's opening
-- its session's heading, the progress line its first tests report on with
`-q`, or, with `-q -s`, whose progress letters carry no percentage, a heading
right below a line of them -- opens one a test printed, captured up to the
line of statistics that closes it, and a run that one captured in turn opens
one inside it the same way, closed by its own statistics alone -- one `-q`
progress line right below another going on with its run. pytest pads every
title, rule, and heading of a run to its terminal's width, so a line of a
section's or a heading's shape narrower than the last heading pytest printed
is one a test printed, and stays captured; any other ends what is read as
captured there, being one pytest might print next. Below a heading reporting
what did not fail -- tests that passed (`-rP`), passed unexpectedly, or
failed as expected (`--xfail-tb`) -- every line reads as captured up to the
next heading, its sections titled as a failure's are; so does every line
below a warnings summary's heading -- the run's, or the final one below its
short summary, for warnings its terminal summary raised -- a warning's text
saying anything. pytest prints one short summary for a run, below every
section, so of the summary headings in one run only the last is pytest's, any
above it one a test printed. Outside anything captured a run opens on its
opening, or, with `-q`, where a run reporting no progress -- one failing
collection alone -- opens: on the errors or failures heading, which pytest
prints before a run's summary, standing in the summary of the run before it;
and on any heading or title below the line of statistics closing a run, below
which pytest prints nothing of that run's -- with `-q -s` a run's progress
letters carry no percentage to open it by. Which lines of statistics close
their run, and which runs a test printed it cut short, the walk over the
whole output settles (`review_findings_pytest_runs`).

With `--tb=line` pytest prints a failure's line traceback last, below the
failure's marked lines and anything it captured, and the exception it gives
is the one the last of those marked lines shows -- or, for an exception
group, which pytest prints in Python's own form in any mode, the group's own,
or, the group holding one exception, that exception's repr and the group's
name (`review_findings_pytest_shapes.says`); so below a rule only a line
giving that exception, at their margin, is one, and it closes what was
captured (`Where`).
"""
from __future__ import annotations

import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType

from orchestrator.workflow.engine import review_findings_pytest_shapes as _shapes, review_findings_summary as _summary

# A heading: a line of equals signs, titling anything or nothing.
HEADING_RE = re.compile(rf"[ \t]*{_shapes.HEADING}[ \t\r]*")

# The headings the failures and the short summary stand under. With
# `--tb=line` a failure has no section of its own under the first: pytest
# prints the file and line it crashed at, and its exception, on one line --
# the file's path holding blanks or colons or neither, though no colon a blank
# follows, as one does the name of an exception, and the line no marked one.
_FAILURES = "FAILURES"
_SUMMARY = "short test summary info"

# The headings a run reporting no progress opens on with `-q`, those pytest
# prints above its short summary; the first of them pytest prints first in a
# run, nothing of the run before it.
ERRORS = "ERRORS"
_SUMMARISED_BELOW = frozenset((_FAILURES, ERRORS))

# The headings pytest reports what did not fail under -- tests that passed
# (`-rP`), passed unexpectedly, or failed as expected (`--xfail-tb`) -- each
# with sections titled as a failure's are, and the warnings a run raised,
# those its terminal summary raised under a heading of their own below the
# short summary, a warning's text saying anything: nothing under them is read.
_UNFAILED = frozenset(("PASSES", "XPASSES", "XFAILURES", "warnings summary", "warnings summary (final)"))

# What opens a run of pytest's: its session's heading, or, with `-q`, the
# progress line its first tests report on, by percentage or count, a letter
# for each outcome -- a subtest's `u`, `y`, or `-` among them.
_LETTER = r"[.FEsxXRuy-]"
STARTED_RE = re.compile(
    rf"[ \t]*(?:=+ test session starts =+|{_LETTER}+[ \t]+\[(?:[ \t]*\d+%|\d+/\d+)\])[ \t\r]*",
)

# A line of progress letters alone, as `-q -s` prints them with no
# percentage, not blank.
LETTERED_RE = re.compile(rf"[ \t]*{_LETTER}+[ \t\r]*")

# A run's opening, read below the line above it: its session's heading, the
# first of its `-q` progress lines -- one right below another goes on with its
# run -- or, with `-q -s`, whose progress letters carry no percentage, the
# heading right below a line of them.
_OPENS_RE = re.compile(
    rf"(?!{STARTED_RE.pattern}\n).*\n{STARTED_RE.pattern}|{LETTERED_RE.pattern}\n{HEADING_RE.pattern}",
)

# A strict XPASS has no crash location, so in its line traceback's stead
# `--tb=line` prints its mark and reason, cut at fifty characters -- pytest 9
# below the same text its report printed above anything it captured.
XPASS_MARK = "[XPASS(strict)]"
_XPASSED_RE = re.compile(rf"[ \t]*(?P<report>{re.escape(XPASS_MARK)}.*?)[ \t\r]*")
CRASHED = r"(?!E[ \t])[^\s:](?:[^:]|:(?! ))*?:\d+: "
LINE_TRACEBACK_RE = re.compile(
    rf"(?P<margin>[ \t]*)(?:{CRASHED}|(?={re.escape(XPASS_MARK)}))(?P<raised>\S.*?)[ \t\r]*",
)

# Where in the output a line stands: under the failures heading, outside any
# titled section, where `--tb=line` prints each failure's line traceback; in
# the short summary below its heading; in a section a title opens; or
# elsewhere, outside any section -- by the heading or title opening the region.
TRACED = "traced"
SUMMARISED = "summarised"
SECTIONED = "sectioned"
ELSEWHERE = ""
_HEADED = MappingProxyType({_FAILURES: TRACED, _SUMMARY: SUMMARISED})

# How far in a marked line stands where none stands above: any line traceback
# stands at that margin or nearer.
_UNMARGINED = sys.maxsize


@dataclass(frozen=True)
class Where:
    """Where a line of the output stands: its region, and whether in what pytest captured below a rule.

    `nested` counts the runs a test printed that the line stands in, each
    captured in the one around it, which `nests` says may be read, and `above`
    is the line above, as walked, with the newline ending it -- a blank one
    above the first; `shown` is the exception the last marked
    line, traceback in Python's own form, or strict XPASS's report outside
    anything captured above it shows, "" once a line traceback giving it
    closes that failure, and `rail` the margin that form's exception is
    awaited at, None where none is; `run` counts the session headings at or
    above the line outside anything captured, and `summaries` the short
    summary headings; `closed` says a line of statistics closed the run above
    the line, no section or heading opening since; `width` is that of the last
    heading pytest printed, 0 before any; `heading` that heading's title, ""
    for none -- the line stands as captured below one reporting what did not
    fail, or a warning; `margin` how far in the last marked line outside
    anything captured below that heading or title stands, past every line for
    none; `native` says the last traceback there, chaining none below it, is
    in Python's own form and no group's, so its exception's message may run on
    in lines of any shape; and `bare` holds the runs pytest 8 printed the
    failures of, each line traceback alone (`review_findings_pytest_runs.Walk.bare`).
    """

    region: str = ELSEWHERE
    captured: bool = False
    nested: int = 0
    shown: str = ""
    run: int = 0
    summaries: int = 0
    nests: bool = True
    closed: bool = False
    width: int = 0
    heading: str = ""
    margin: int = _UNMARGINED
    rail: str | None = None
    native: bool = False
    above: str = "\n"
    bare: frozenset[int] = frozenset()

    def stands(self, region: str) -> bool:
        """Whether the line stands in `region`, outside anything captured."""
        return self.region == region and not self.captured

    def reports(self, line: str, last: Mapping[int, int]) -> bool:
        """Whether `line`, standing here, may report a failure of its run, `last` counting each run's summary headings.

        It stands in its run's last short summary -- pytest prints a run's
        short summary last, so a summary heading above another in one run is
        one a test printed -- or, where the output holds no summary heading
        (`last` empty), quoting the summary lines alone, outside anything
        captured, as a section quoted above them is not, and below no heading
        and no run's opening: below those pytest prints summary lines under
        their heading alone, and a run printed with `-rN` none, so a line of
        their shape there is a traceback's. Or it says pytest
        refused the run before running any test: pytest prints that error
        outside any section, a run it refused having none, nor a summary, so
        a line of its shape in a section or in anything captured is a test's
        or its traceback's, however little else the output holds.
        """
        refused = _summary.SummaryLine.refused(line) is not None
        summarised = self.stands(SUMMARISED) and last[self.run] == self.summaries
        bare = not (self.run or self.width)
        quoted = bare and not (last or self.captured or refused)
        return summarised or quoted or (refused and self.stands(ELSEWHERE))

    def below(self, line: str) -> Where:
        """Where `line`, the line below the one this says, stands, read with this line above it (`_below`)."""
        return replace(self._below(line), above=f"{line}\n")

    def _below(self, line: str) -> Where:
        """Where `line`, the line below the one this says, stands, all but the line above it.

        A heading opens a region, and a title the region of its section,
        closing the heading's; a rule opens what pytest captured, and the next
        line opening a section closes that -- as does the line traceback
        `--tb=line` prints last for a failure, below anything it captured,
        giving the exception its marked lines, or a strict XPASS's report,
        showed, at their margin -- one of its shape set out further is the
        capture's own -- and that failure shows nothing more. A run's opening
        in what was captured opens a run a test printed -- inside one, a run
        it captured in turn, each closed by its own line of statistics alone;
        outside it, a run of pytest's own, which its line of statistics closes
        -- a heading or not -- ending its short summary, and anything captured,
        too: a line of statistics that closes nothing is walked as none
        (`review_findings_pytest_runs.Walk`).
        """
        if self.nested:
            deeper = self.nests and _OPENS_RE.fullmatch(self.above + line) is not None
            closes = _shapes.STATS_RE.fullmatch(line) is not None
            return replace(self, nested=self.nested + deeper - closes)
        opened = self._opened(line)
        if opened is not None:
            return opened
        lined = LINE_TRACEBACK_RE.fullmatch(line)
        crashed = lined is not None and len(lined["margin"]) <= self.margin
        if crashed and _shapes.says(self.shown, lined["raised"]):
            return replace(self, captured=False, shown="")
        return self if self.captured else self._shown(line)

    def _shown(self, line: str) -> Where:
        """Where `line`, outside anything captured, stands, for the exception it shows.

        A marked line shows what it says, at its margin; a traceback in
        Python's own form -- an exception group's, in any mode -- the first
        line at its header's margin, or its rail's; a strict XPASS's report
        its mark and reason, save in a run pytest 8 printed (`bare`), where
        each mark is a line traceback of its own; and a line chaining another
        traceback leaves the one above it no longer the last.
        """
        marked = _shapes.MARKED_RE.fullmatch(line)
        header = _shapes.NATIVE_HEADER_RE.fullmatch(line)
        xpassed = None if self.run in self.bare else _XPASSED_RE.fullmatch(line)
        if marked is not None:
            return replace(
                self, shown=marked.group("error") or self.shown,
                margin=len(marked.group("margin")),
            )
        if header is not None:
            rail = _shapes.rail(header)
            return replace(self, rail=rail, native=not rail.strip())
        if _shapes.CHAINED_RE.fullmatch(line):
            return replace(self, native=False)
        said = xpassed["report"] if xpassed else _shapes.past(line, self.rail)
        if not said[:1].strip():
            return self
        return replace(self, shown=said.rstrip(), rail=None)

    def _opened(self, line: str) -> Where | None:
        """Where `line` stands where it opens or closes a run, or opens a section; None where it does none of those.

        A run's opening in what was captured opens a run a test printed, where
        such a run may be read -- as does a heading right below a `-q -s` run's
        progress letters there, which carry no percentage to open it by -- and
        outside it stands first in its own run; a line opening a section opens
        what `_opening` says, and in what was
        captured only one as wide as the last heading pytest printed does
        anything, one narrower being a test's; and a line of statistics closes
        its run, that run's short summary and anything captured with it --
        `-q` prints them right below a test's captured output.
        """
        started = STARTED_RE.fullmatch(line) is not None
        opens = _OPENS_RE.fullmatch(self.above + line) is not None
        if opens and self.captured and self.nests:
            return replace(self, nested=1)
        if started and not self.captured:
            return Where(
                run=self.run + 1, summaries=self.summaries,
                nests=self.nests, width=self.width, bare=self.bare,
            )
        section = _shapes.SECTION_RE.fullmatch(line)
        width = self.width if section is None else len(section.group("line"))
        if self.captured and width < self.width:
            return None
        if _shapes.STATS_RE.fullmatch(line):
            return replace(self, region=ELSEWHERE, captured=False, closed=True)
        return None if section is None else self._opening(section)

    def _opening(self, opened: re.Match[str]) -> Where:
        """Where the line `opened` reads as opening a section stands: in what pytest captured, or the region it opens.

        A line of statistics closes a run -- printed as a heading or, with
        `-q`, not -- and pytest prints nothing of a run's below it, so any
        heading or title below one opens a run of its own: a run's progress
        letters, printed with `-q -s`, carry no percentage to open it by. So
        does the errors or failures heading where it stands in a short
        summary, which pytest prints below it in any one run. Below a heading
        reporting what did not fail, every section -- its title among them --
        reads as captured, up to the next heading.
        """
        if opened.group("rule"):
            return replace(self, captured=True)
        named = opened.group("heading") or ""
        region = _HEADED.get(named, ELSEWHERE) if opened.group("equals") else SECTIONED
        heading = named if opened.group("equals") else self.heading
        reopens = self.closed or (named in _SUMMARISED_BELOW and self.stands(SUMMARISED))
        return Where(
            region,
            captured=heading in _UNFAILED,
            shown=self.shown,
            run=self.run + int(reopens),
            summaries=self.summaries + int(region == SUMMARISED),
            nests=self.nests,
            closed=_shapes.STATS_RE.fullmatch(opened.string) is not None,
            width=len(opened.group("line")) if opened.group("equals") else self.width,
            heading=heading,
            bare=self.bare,
        )
