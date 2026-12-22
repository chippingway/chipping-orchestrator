# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The walk settling where each line of pytest's output stands, and which of its lines of statistics close a run.

Where a line stands (`review_findings_pytest_regions.Where`) is read below
the line above it, and some of it only the lines below say, so the walk over
the output is walked again over what it read wrong until it reads nothing
wrong (`Walk`). A run a test printed is captured up to the line of statistics
that closes it; where only the output's last such line, or none, closes it,
the test cut it short, and it is read as no run from its opening on, lest
that hide the run's own summary, every run a test printed above it still read
as one. A line of statistics standing in a section's text, or in what pytest
captured, closes its run only where nothing of that run can follow it -- `-q`
prints them right below either where a run prints no summary: the output
ends below it, a `-q -s` run's progress letters follow, or the next line is
one pytest prints beginning a run alone -- its opening, the errors heading, a
conftest or a plugin it could not load -- or the error refusing it; or
pytest's banner of a run it stopped early -- its collection interrupted, say
-- stands right above it; or the first line of pytest's own shapes below it,
past any text a runner printed between two runs, is a heading, as a `-q
--tb=no` run reporting no progress opens on, right below a blank line --
pytest ending its progress line before a run's terminal summary, a blank one
where it printed no progress, and printing that summary's headings right
below a section's text or what it captured -- or a run's opening that nothing
of a run around the one it opens follows below that one's statistics, as
something would a run a test printed below a line of their shape; or the
next line is a heading right below them in a section's text below no
traceback in Python's own form -- a group's aside, its rail setting out every
line -- since only such a traceback's message runs on there in lines of their
shape, a marked traceback's in marked lines. A section's text ends there too.
Below any other line it is that text's own, as an exception's message may say
it, and closes nothing (`Walk`).

With `--tb=line` a failed test has no section: under the failures heading,
pytest prints the file and line it crashed at -- the test's, or a helper's --
and its exception on one line, at the margin of the failure's marked lines
above it, and each such line is a section titled by nothing (`Walk.traced`,
which `review_findings_pytest.PytestOutput.take` reads for a summary line
naming a test); one of its shape set out further is their explanation's, as
an assertion's diff may hold one. A strict XPASS has no crash location, so
pytest prints its mark and reason in that line's stead, cut at fifty
characters -- pytest 9 below the same text its report printed above anything
it captured, read as its section, the line repeating it closing the capture
and no section of its own; pytest 8 that line alone, its section. pytest 9
prints no line traceback of a crash right below the failures heading or
another line traceback, its report standing between, so a run where one
stands so is pytest 8's, each mark in it a failure's own, however alike two
in turn (`Walk.bare`).
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from itertools import accumulate, compress, count, dropwhile, filterfalse, takewhile
from operator import gt

from orchestrator.workflow.engine import review_findings_pytest_regions as _regions, review_findings_summary as _summary
from orchestrator.workflow.engine.review_findings_pytest_shapes import BLANKS, HELD_UNTIL_RE, LOADING_RE, STATS_RE, says

# The sources of the run structure's shapes that the patterns below compose.
_STARTED = _regions.STARTED_RE.pattern
_LINE_TRACEBACK = _regions.LINE_TRACEBACK_RE.pattern
_HEADING = _regions.HEADING_RE.pattern

# The errors heading, which a run reporting no progress opens on with `-q`,
# pytest printing it first in a run, nothing of the run before it.
_ERRORS_RE = re.compile(rf"[ \t]*=+ {_regions.ERRORS} =+[ \t\r]*")

# pytest 9 prints each failure's report above its line traceback -- marked
# lines, a group's traceback, what it captured -- and pytest 8 the line alone:
# a line traceback of a crash right below the failures heading, or another
# line traceback, with the newline ending it, is pytest 8's.
_CRASHED_RE = re.compile(rf"[ \t]*{_regions.CRASHED}\S.*")
_BARED_RE = re.compile(rf"(?:{_LINE_TRACEBACK}|{_HEADING})\n")

# What pytest prints beginning a run alone: its opening, the errors heading a
# `-q` run failing collection alone opens on, the line saying a conftest it
# could not load, or a traceback in Python's own form at the margin, as for a
# plugin it could not import.
_BEGINS_RE = re.compile(
    rf"{_STARTED}|{_ERRORS_RE.pattern}|[ \t]*{LOADING_RE.pattern}[ \t\r]*"
    r"|Traceback \(most recent call last\):[ \t\r]*",
)

# A line of pytest's own that a runner's text between two of its runs is
# none of: one opening a section, a line of statistics, or a run's opening.
_PIVOT_RE = re.compile(f"{HELD_UNTIL_RE.pattern}|{_STARTED}")

# The banner pytest prints right above a run's statistics where it stopped
# the run early -- collection interrupted, `-x` stopping, a keyboard's
# interrupt.
_BANNER_RE = re.compile(r"[ \t]*!{3,} \S.* !{3,}[ \t\r]*")

# The regions a section's text stands in: a titled section, and the failures
# heading's line tracebacks.
_HELD = frozenset((_regions.SECTIONED, _regions.TRACED))


@dataclass(frozen=True)
class Walk:
    """A walk over the output for where each of its lines stands (`Where`), walked again over what it read wrong.

    `texts` are the numbers of the lines of statistics read as a section's or
    a capture's own text, closing nothing (`_closes`), walked as blank; from
    line `unnested` on, no run's opening in what was captured opens a run a
    test printed; and `bare` are the runs pytest 8 printed the failures of
    with `--tb=line`, a line traceback of a crash standing right below the
    failures heading or another line traceback, where each strict XPASS's
    mark is its own, none repeating its report.
    """

    lines: Sequence[str]
    texts: frozenset[int]
    unnested: int
    bare: frozenset[int] = frozenset()

    @classmethod
    def of(cls, lines: Sequence[str]) -> Walk:
        """The walk over `lines` that reads none wrong, each walked again until it does not (`settled`)."""
        walk = cls(lines, frozenset(), len(lines))
        settled = walk.settled()
        while settled is not None:
            walk, settled = settled, settled.settled()
        return walk

    @cached_property
    def read(self) -> list[str]:
        """The lines as walked: each of `texts` blank."""
        blank = dict.fromkeys(self.texts, "")
        return [blank.get(number, line) for number, line in enumerate(self.lines)]

    @cached_property
    def wheres(self) -> tuple[_regions.Where, ...]:
        """Where each line walked stands, the first of them above every line."""
        nesting = self.read[:self.unnested]
        unnesting = self.read[self.unnested:]
        head = tuple(accumulate(
            nesting, _regions.Where.below, initial=_regions.Where(bare=self.bare),
        ))
        unnested = replace(head[-1], nests=False)
        tail = tuple(accumulate(unnesting, _regions.Where.below, initial=unnested))
        return head + tail[1:]

    def settled(self) -> Walk | None:
        """The walk reading what this one read wrong as it is; None where this one read nothing wrong.

        A line of statistics this walk reads closing a run where it closes
        none is read as text (`_closes`); and a run a test printed that no line
        of statistics closes but the output's last -- the run's own -- or none,
        which the test cut short, is read as no run from its opening on, lest
        that hide the run's own summary, every run the test printed above it
        still read as one; and each run pytest 8 printed is read as such
        (`bare`). Each of those only grows, so the walks settle.
        """
        texts = self.texts.union(
            filterfalse(self._closes, compress(count(), map(STATS_RE.fullmatch, self.read))),
        )
        unnested = self._unnested()
        bare = self.bare.union(
            where.run for line, where in zip(self.read, self.wheres)
            if where.stands(_regions.TRACED)
            and _CRASHED_RE.fullmatch(line) and _BARED_RE.fullmatch(where.above)
        )
        if texts == self.texts and unnested == self.unnested and bare == self.bare:
            return None
        return replace(self, texts=texts, unnested=unnested, bare=bare)

    def traced(self, number: int) -> str | None:
        """The exception the line traceback `--tb=line` printed on line `number` gives; None for none.

        pytest prints one under the failures heading, outside any titled
        section and anything captured, at the margin of the failure's marked
        lines above it; a line of its shape set out further is their
        explanation's, as an assertion's diff may hold one. A strict XPASS's
        is its mark and reason where its report did not print them above it:
        pytest 9 prints that report first, read as its section in the line's
        stead, and pytest 8 the line alone, in a run each mark of which is a
        failure's own (`bare`).
        """
        before, where = self.wheres[number:number + 2]
        lined = _regions.LINE_TRACEBACK_RE.fullmatch(self.read[number])
        if lined is None or not where.stands(_regions.TRACED):
            return None
        raised = lined["raised"]
        repeated = raised.startswith(_regions.XPASS_MARK) and says(before.shown, raised)
        return None if repeated or len(lined["margin"]) > where.margin else raised

    def _closes(self, number: int) -> bool:
        """Whether line `number`, of statistics, closes its run.

        It does wherever it stands outside a section's text and anything
        captured, a run a test printed closing on its own statistics alone
        (`Where`). Inside, pytest prints nothing of a run below its statistics
        -- `-q` prints them right below a section's text, or what it captured,
        where a run prints no summary -- but a test may print a line of their
        shape there, or raise an exception saying it, so what stands below
        them says whether they close their run (`_closing`) -- save where
        pytest's banner of a run it stopped early stands right above them, as
        it does above its own alone: a run whose collection was interrupted,
        say, below which the next run may open on its summary's heading
        whatever its traceback's form.
        """
        above = self.wheres[number]
        if above.nested or not (above.captured or above.region in _HELD):
            return True
        if number and _BANNER_RE.fullmatch(self.read[number - 1]):
            return True
        return _closing(self.read[number + 1:], above)

    def _unnested(self) -> int:
        """The line from which no run's opening in what was captured opens a run a test printed.

        It is the opening of the last run a test printed, where no line of
        statistics but the output's last closes it, and `unnested` where that
        stands below or every run a test printed closes above the output's
        last line of statistics.
        """
        stats = list(compress(count(), map(STATS_RE.fullmatch, self.read)))
        nested = [where.nested for where in self.wheres]
        last = stats[-1] if stats else -1
        if not (nested[last] or nested[-1]):
            return self.unnested
        # The opening is the last line below which a run a test printed is
        # read, the line above it read in none.
        opened = map(gt, nested[1:], nested)
        return min(self.unnested, max(compress(count(), opened)))


def _closing(below: Sequence[str], where: _regions.Where) -> bool:
    """Whether the lines `below` a line of statistics, standing as `where` says, show it closes its run.

    They do where nothing of pytest's own shapes (`_PIVOT_RE`) stands below
    it; where the next line past blank ones is a `-q -s` run's progress
    letters, carrying no percentage, or one pytest prints beginning a run
    alone -- its opening, the errors heading a `-q` run failing collection
    alone opens on, a conftest or a plugin it could not load -- or the error
    refusing it; or where the first line of pytest's shapes below it is a
    heading, as a `-q --tb=no` run reporting no progress opens on: right
    below a blank line, since pytest ends its progress line before a run's
    terminal summary -- a blank one where it printed no progress -- and
    prints that summary's headings right below a section's text or what it
    captured; or right below the statistics, in a section's text below no
    traceback in Python's own form but a group's (`Where.native`), since
    only such a traceback's message runs on there in lines of their shape, a
    marked traceback's in marked lines. A runner may print text between two
    of pytest's runs, and a test a line of their shape and text above a run
    it printed, so where that first line is a run's opening past text, the
    statistics close their run where nothing of a run around the one it opens
    follows that one's statistics -- read so in turn, as though captured.
    """
    texts = list(takewhile(lambda line: not _PIVOT_RE.fullmatch(line), below))
    following = next((line for line in below if line.strip(BLANKS)), "")
    if len(texts) == len(below) or _regions.LETTERED_RE.fullmatch(following):
        return True
    if _summary.SummaryLine.refused(following) is not None or _BEGINS_RE.fullmatch(following):
        return True
    pivot = below[len(texts)]
    if _regions.STARTED_RE.fullmatch(pivot):
        # Texts hold no statistics, so the first line of them below closes the
        # run that opening starts, a test's or not.
        ending = list(dropwhile(lambda line: not STATS_RE.fullmatch(line), below))
        return _closing(ending[1:], replace(where, captured=True))
    spaced = bool(texts) and not texts[-1].strip(BLANKS)
    return _regions.HEADING_RE.fullmatch(pivot) is not None and (
        spaced or not (texts or where.captured or where.native)
    )
