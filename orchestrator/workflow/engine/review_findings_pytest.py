# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What pytest's output says beside its short summary: the sections it printed, and where its summary lines stand.

By default pytest closes a run on a short summary naming each failure on a
line of its own, and above it prints a section for each, titled between
underscores -- as few as one each side where the title is long: a failed test's by the
test's name, one whose fixture failed by `ERROR at setup of` or `ERROR at
teardown of` and that name, and one pytest failed collecting by `ERROR
collecting` and what it collected. A conftest or a plugin pytest could not load
before running any test is read as a section too (`_unstarted`). Where each line
stands is read through `review_findings_pytest_runs`.

Tests in different modules may share a name, and their sections a title, so
each summary line takes a section of its own (`PytestOutput.take`): one of its
own run -- a run printed with `--tb=no` has none, and borrows none of the next
run's -- and of those the first no line before it took, since pytest prints
the sections of the failures, and of the errors, each in its summary lines'
order, the one whose exception the line's own error opens where one does.
"""
from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass
from itertools import chain, compress, count, takewhile

from orchestrator.workflow.engine.review_findings_pytest_regions import ELSEWHERE, SUMMARISED, Where
from orchestrator.workflow.engine.review_findings_pytest_runs import Walk
from orchestrator.workflow.engine.review_findings_pytest_shapes import (
    BLANKS,
    HELD_UNTIL_RE,
    LOADING_RE,
    exception,
    says,
)

# A section's title, padded as `review_findings_pytest_shapes.SECTION_RE` says.
_TITLE_RE = re.compile(r"[ \t]*_+ (?P<title>(?=.*[^_ \t\r]).+?) _+[ \t\r]*")

# What a section's title says failed outside a test's own body: a fixture's
# setup or teardown of the test it names, or a collection of what it names.
_PHASES = ("setup", "teardown")
_IN_PHASE = "ERROR at {phase} of {name}"
_PHASE_TITLE_RE = re.compile(r"ERROR at (?P<phase>setup|teardown) of (?P<name>.+)")
_COLLECTING_TITLE_RE = re.compile(r"ERROR collecting (?P<subject>.+)")
COLLECTION = "collection"

# What pytest prints failing before it runs any test, beside a conftest it
# could not load: a plugin it could not import, the last line of its
# traceback.
_IMPORTING_RE = re.compile(r'ImportError: Error importing plugin "(?P<subject>.+?)": .+')
CONFTEST = "conftest"
PLUGIN = "plugin"

# What a section says failed where its title says nothing of a phase: the
# test it names, or -- untitled, as `--tb=line` prints a failure -- nothing.
_IN_TEST = ""
_UNTITLED = ""

# The banner saying collection was interrupted, read among its run's own summary
# lines alone: in a section, a line of its shape may be an exception's message.
_INTERRUPTED_RE = re.compile(r"[ \t]*!+ Interrupted: \d+ errors? during collection !+[ \t\r]*")

# What parts a node ID's path from its test and each class from what it
# holds, what opens its parameters, and what parts a class in a test's name.
_NODE_SEPARATOR = "::"
_OPENING_BRACKET = "["
_NAME_SEPARATOR = "."

# pytest's mark of a message it cut short.
_ELLIPSIS = "..."

_UNPHASED = ("", "")


@dataclass(frozen=True)
class Section:
    """One section pytest printed: its title, the exception it shows, "" for none, and the run it stands in."""

    title: str
    raised: str
    run: int

    @classmethod
    def read(cls, title: str, lines: Iterable[str], run: int) -> Section:
        """The section of `run` titled `title` above `lines`, its exception the one its last traceback shows.

        It holds the lines up to the next that opens a section, or that closes
        the run with its statistics, as a run printing no summary does right
        below its last section, a conftest it could not load said below that;
        its exception is read off those lines
        (`review_findings_pytest_shapes.exception`).
        """
        held = list(takewhile(lambda line: not HELD_UNTIL_RE.fullmatch(line), lines))
        return cls(title, exception(held), run)

    @property
    def failed(self) -> tuple[str, str]:
        """What this section says failed, by its title: the phase, and what failed in it.

        A collection pytest failed is said with the path it collected, a
        fixture's setup or teardown with the name of its test, a conftest or
        a plugin pytest could not load before running any test with its path
        or name, and a test's own failure with its name and no phase ("") --
        one `--tb=line` printed untitled names nothing.
        """
        collecting = _COLLECTING_TITLE_RE.fullmatch(self.title)
        phased = _PHASE_TITLE_RE.fullmatch(self.title)
        loading = LOADING_RE.fullmatch(self.title)
        importing = _IMPORTING_RE.fullmatch(self.title)
        if collecting is not None:
            return COLLECTION, collecting.group("subject")
        if phased is not None:
            return phased.group("phase", "name")
        if loading is not None:
            return CONFTEST, loading.group("subject")
        if importing is not None:
            return PLUGIN, importing.group("subject")
        return _IN_TEST, self.title


class PytestOutput:
    """A check's output read for the sections pytest printed, each taken by one summary line at most.

    `sections` are those sections, in order, a failure pytest printed before
    running any test first; and `titled` what each says failed
    (`Section.failed`) -- the name of each test pytest printed one for, its
    failure's or its fixture's, among them -- with the run it stands in, a
    run's summary lines naming only its own.
    """

    def __init__(self, lines: Sequence[str]) -> None:
        self.lines = lines
        self._walk = Walk.of(lines)
        self._wheres = self._walk.wheres[1:]
        unstarted = _unstarted(self._walk.read, self._wheres)
        self.sections = tuple(chain(unstarted, self._read()))
        self.titled = frozenset(
            (section.failed[1], section.run) for section in self.sections
        )
        # The lines pytest's short summary lines, or the error refusing a
        # run, may stand on (`Where.reports`), each with the run it reports on.
        last = {where.run: where.summaries for where in self._wheres if where.region == SUMMARISED}
        self.summary = [
            (line, where.run)
            for line, where in zip(lines, self._wheres, strict=True)
            if where.reports(line, last)
        ]
        self._interrupted = frozenset(
            run for line, run in self.summary if _INTERRUPTED_RE.fullmatch(line)
        )
        self._taken: set[int] = set()

    def showing(self, node: str, error: str, run: int) -> int | None:
        """The number of the first section of `run` no line took yet showing what `error` opens; None for none.

        It is a section pytest printed for the test `node` names -- its
        failure's or its fixture's -- or a failure `--tb=line` printed
        untitled, which names no test, whose exception the `error` a summary
        line of `run` gives after `node` opens, pytest's ellipsis aside.
        """
        name = self.name(node)
        shown = error.removesuffix(_ELLIPSIS)
        shows = (
            section.run == run
            and section.failed[1] in {name, _UNTITLED}
            and says(section.raised, shown)
            for section in self.sections
        )
        untaken = (number for number in compress(count(), shows) if number not in self._taken)
        return next(untaken, None) if name else None

    def take(self, titles: Collection[str], error: str, run: int) -> Section | None:
        """The section titled one of `titles` a summary line of `run` giving `error` reports; None for none.

        It is the first such section of the line's run no line took before,
        the one whose exception `error` opens -- pytest's ellipsis aside --
        where one does, and is taken. One `--tb=line` printed untitled names
        no test, so it goes to a line giving an error only where that error
        opens its exception: a failure whose report is text alone -- a
        plugin's, say, though not a strict XPASS's -- gets a line of no shape
        read here in its line traceback's stead, so its line takes none
        rather than the next failure's.
        """
        shown = error.removesuffix(_ELLIPSIS)
        untaken = [
            index for index, section in enumerate(self.sections)
            if section.title in titles and section.run == run and index not in self._taken
            and (section.title or not shown or says(section.raised, shown))
        ]
        opened = [
            index for index in untaken
            if says(self.sections[index].raised, shown)
        ]
        index = next(chain(opened, untaken), None)
        if index is None:
            return None
        self._taken.add(index)
        return self.sections[index]

    def phase(self, node: str, error: str, run: int) -> tuple[str, str]:
        """The phase of the test `node` names whose section a line of `run` giving `error` reports, and its exception.

        A test may fail in its setup and its teardown both, each with a
        section and a summary line of its own. Both are "" where no section is
        left for the line.
        """
        name = self.name(node)
        titles = {_IN_PHASE.format(phase=phase, name=name): phase for phase in _PHASES}
        section = self.take(titles, error, run)
        return _UNPHASED if section is None else (titles[section.title], section.raised)

    def collection(self, node: str, error: str, run: int) -> str | None:
        """The exception pytest failed collecting `node` with, "" for none; None where nothing says it failed to.

        pytest failed collecting `node` itself, or the path holding it, where
        a section says so -- the one a summary line of `run` giving `error`
        reports (`take`), whatever the path's shape -- and where that run says
        collection was interrupted.
        """
        path = node.partition(_NODE_SEPARATOR)[0]
        titles = {
            section.title for section in self.sections
            if _collects(section, (node, path))
        }
        section = self.take(titles, error, run)
        if section is not None:
            return section.raised
        return "" if run in self._interrupted else None

    @classmethod
    def name(cls, node: str) -> str:
        """The name pytest titles the section of the test `node` names by.

        That is the ID past its path, a dot parting each class from what it
        holds; the parameters stay as they are, separators they hold too.
        """
        scope, bracket, ids = node.partition(_NODE_SEPARATOR)[2].partition(_OPENING_BRACKET)
        return f"{scope.replace(_NODE_SEPARATOR, _NAME_SEPARATOR)}{bracket}{ids}"

    def _read(self) -> Iterator[Section]:
        """Each section the output holds, in order: each titled one, and an untitled one for each line traceback read.

        A title stands outside anything captured -- a title a run a test
        printed holds is that run's. Which line tracebacks are read is
        `Walk.traced`'s to say.
        """
        for number, where in enumerate(self._wheres):
            line = self.lines[number]
            titled = None if where.captured else _TITLE_RE.fullmatch(line)
            if titled is not None:
                yield Section.read(
                    titled["title"], self._walk.read[number + 1:], where.run,
                )
            raised = self._walk.traced(number)
            if raised is not None:
                yield Section(_UNTITLED, raised, where.run)


def _collects(section: Section, subjects: Iterable[str]) -> bool:
    """Whether `section` says pytest failed collecting one of `subjects`.

    pytest titles it by a path relative to its root directory, and its summary
    line names one relative to where it ran, so either spelling may end on the
    other at a directory's boundary. A section saying nothing of a collection
    says it of none.
    """
    phase, collected = section.failed
    titled = f"/{collected}" if phase == COLLECTION else ""
    rooted = (f"/{subject}" for subject in subjects)
    alike = (titled.endswith(spelled) or spelled.endswith(titled) for spelled in rooted)
    return bool(titled) and any(alike)


def _unstarted(lines: Sequence[str], wheres: Sequence[Where]) -> Iterator[Section]:
    """Each failure pytest printed before it ran any test, as a section of its own.

    A conftest it could not load is titled by the line saying so, its
    exception the one the traceback below it shows; a plugin it could not
    import by the last line of its traceback, which is its exception too.
    pytest prints either outside every section, summary, and capture, so a
    line of their shape read as standing anywhere else (`Where`) -- in a test's
    traceback raising such an exception, or in what pytest captured from a
    test -- is none.
    """
    for number, where in enumerate(wheres):
        line = lines[number].strip(BLANKS) if where.stands(ELSEWHERE) else ""
        loading = LOADING_RE.fullmatch(line)
        importing = _IMPORTING_RE.fullmatch(line)
        if loading is not None:
            yield Section.read(line, lines[number + 1:], where.run)
        if importing is not None:
            yield Section(line, line, where.run)
