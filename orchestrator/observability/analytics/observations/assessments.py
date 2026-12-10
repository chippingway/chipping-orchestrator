# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read the scores a developer's reply gives the numbered items of the change request its prompt delivered.

A prompt delivering a change request (`DeliveredFindings`) asks for one
`finding-assessments v1` line above the report outcome: a JSON object keyed
by item number, each entry an object of an integer `score` from 1 to 5 on
rubric `RUBRIC_VERSION` and a non-blank `explanation`. The line is placed,
bounded, and versioned as a task snapshot's is (`AttachmentLines.placed`); a
payload that is no single object is `malformed`, no line where items were
delivered `missing`, one line where none were `unrequested`, and two lines a
`duplicate` either way. A request numbering no item is still delivered, its
line an empty object. Beside such a problem nothing is scored.

Otherwise each valid entry is kept (`Assessment`) whatever its neighbours
hold, and each other item the line writes is unscored with its `Category`:
no delivered item, disagreeing entries for one item, a shape other than those
two members, or a score or explanation that is missing or invalid -- a
boolean, string, or float is never converted into a score. A delivered item
the line leaves out is unscored too, its score missing. A kept explanation
names the span of the reply its JSON string is written in, quotes aside, for
the redaction.
"""
from __future__ import annotations

import contextlib
import json
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from enum import StrEnum

from orchestrator.observability.analytics import sink
from orchestrator.observability.analytics.observations import attachments, findings

# The rubric the prompt's scores are asked on (`prompt_notes`, where it is spelled).
RUBRIC_VERSION = 1

SCORE = "score"

EXPLANATION = "explanation"

# What a prompt asks an explanation to stay within. The telemetry copy is
# bounded more generously (`bounds.EXPLANATION_CHARS`).
EXPLANATION_REQUEST_CHARS = 200

SCORES = range(1, 6)

# The line a prompt teaches, spelled from the vocabulary it is read by.
TEMPLATE = (
    f"{attachments.PREFIX} {attachments.FINDING_ASSESSMENTS} v{attachments.FINDING_ASSESSMENTS_VERSION} "
    f'{{"1": {{"{SCORE}": <1 to 5>, "{EXPLANATION}": "<one sentence>"}}, "2": ...}}'
)

# One JSON string as a payload writes it, quotes included. Only a string can
# hold a quote, so a payload's strings are these tokens, in order.
_STRING_RE = re.compile(r'"(?:[^"\\]|\\.)*"')

# An item's number as a delivered item's key spells it: no sign, no leading zero.
_POSITION_RE = re.compile("[1-9][0-9]{0,8}")

_MEMBERS = (SCORE, EXPLANATION)

# How many objects down members are read: the line's, then each entry's.
_DEPTH = 2

# The member names an entry holds, sorted: both, once each.
_ACCEPTED = sorted(_MEMBERS)


@dataclass(frozen=True)
class DeliveredFindings:
    """The change request one developer prompt delivered: its review reference and how many items it numbered.

    `head` and `report` are what it was reviewed over, None where the road read only its post.
    """

    review_ref: str
    count: int
    head: str | None = None
    report: tuple | None = None

    @classmethod
    def of(
        cls, reference: Callable[[], str], read: findings.FindingsRead, **reviewed: object,
    ) -> DeliveredFindings | None:
        """What a prompt quoting feedback delivers, named by what `reference` answers, even where it numbers no item.

        Counted off what `read` answers, the feedback's reading as the review
        batch reads it (`findings.read_findings`), behind a guard of its own:
        a failure is warned of and delivers nothing, so the prompt asks
        nothing and the launch goes on as without one.
        """
        try:
            return cls._counted(reference, len(read().spans), reviewed)
        except Exception as error:  # noqa: BLE001 - an analytics request is lost, never the launch
            failure = type(error).__name__
        with contextlib.suppress(Exception):
            sink.log.warning("analytics: could not read the findings a prompt delivers (%s); asking none", failure)
        return None

    @classmethod
    def _counted(cls, reference: Callable[[], str], count: int, reviewed: dict) -> DeliveredFindings:
        """`count` items, perhaps none, named by what `reference` answers, beside `reviewed`."""
        return cls(reference(), count, **reviewed)


class Category(StrEnum):
    """Why one entry of a line that read is unscored, spelled as its diagnostic is."""

    UNDELIVERED = "undelivered"
    CONFLICTING = "conflicting"
    MALFORMED_ENTRY = "malformed_entry"
    SCORE_MISSING = "score_missing"
    SCORE_INVALID = "score_invalid"
    EXPLANATION_MISSING = "explanation_missing"


# An item no score is kept for: why, and its number where its key names a delivered item.
_Unscored = tuple[Category, int | None]

# One member of an object, its name and its value, and every member of one in order.
_Member = tuple[str, "_Json"]
_Members = tuple[_Member, ...]

# The lines of a reply a reading refuses.
_Lines = tuple[re.Match[str], ...]


@dataclass(frozen=True)
class Assessment:
    """One valid entry: the item's number, its score, its explanation decoded, and the reply's span it is written in."""

    position: int
    score: int
    explanation: str
    written_at: tuple[int, int]

    @classmethod
    def holds(cls, score: object) -> bool:
        """Whether `score` is one an assessment holds: an integer from 1 to 5, never a boolean, float, or string."""
        return isinstance(score, int) and not isinstance(score, bool) and score in SCORES


@dataclass(frozen=True)
class AssessmentsReading:
    """What one reply's finding-assessments line reads as, against what its prompt delivered.

    Beside the line's own `problem` nothing is scored; otherwise `unscored`
    pairs each unkept item's category with its number where it names a
    delivered one. `found` counts the kind's lines, `entries` the line's.
    """

    assessments: tuple[Assessment, ...]
    unscored: tuple[_Unscored, ...]
    problem: attachments.AttachmentProblem | None
    found: int
    entries: int = 0

    @classmethod
    def refusing(cls, category: attachments.Problem, lines: _Lines, found: int) -> AssessmentsReading:
        """The reading of a reply whose `lines` are refused for `category`, nothing scored."""
        spans = tuple(line.span() for line in lines)
        return cls((), (), attachments.AttachmentProblem(category, spans), found)


def read_assessments(
    attachment: attachments.AttachmentLines, delivered: DeliveredFindings | None,
) -> AssessmentsReading:
    """Read the reply's one finding-assessments line against `delivered`, None where the prompt delivered nothing.

    Two lines are a duplicate whatever was delivered; one where nothing was is unrequested.
    """
    placed = attachment.placed(attachments.FINDING_ASSESSMENTS)
    if delivered is None and placed.found < 2:
        unrequested = attachment.read_by(attachments.FINDING_ASSESSMENTS)
        return AssessmentsReading.refusing(attachments.Problem.UNREQUESTED, unrequested, placed.found)
    if placed.line is None:
        return AssessmentsReading((), (), placed.problem, placed.found)
    members = _Json.payload(placed.line.group("payload"))
    if members is None:
        return AssessmentsReading.refusing(attachments.Problem.MALFORMED, (placed.line,), placed.found)
    entries = _Entries(delivered.count, placed.line.start("payload"), members)
    return AssessmentsReading(*entries.read(), None, placed.found, len(members))


@dataclass(frozen=True)
class _Json:
    """One JSON value of a payload: decoded, the payload's span a string is written in, an object's members."""

    decoded: object
    span: tuple[int, int] | None = None
    members: _Members | None = None

    @classmethod
    def payload(cls, text: str) -> _Members | None:
        """The members of the one object `text` holds, each string matched to its token; None for anything else.

        Each object decodes as the tuple of its members as written, so a name
        written twice is kept twice rather than settled as the last, and an
        integer past the digits `int` converts as the float no score holds.
        `NaN` and the infinities, constants JSON lacks, fail as `int` reads them.
        A value nested deeper than an entry's members is stepped over, so its
        depth costs its neighbours nothing.
        """
        try:
            read = json.loads(text, object_pairs_hook=tuple, parse_int=cls._integer, parse_constant=int)
        except (ValueError, RecursionError):
            return None
        if not isinstance(read, tuple):
            return None
        return cls._of(read, _STRING_RE.finditer(text), _DEPTH).members

    @classmethod
    def disagree(cls, written: list[_Json]) -> bool:
        """Whether `written` say different things, members in any order alike; entries too deep to spell do."""
        try:
            return len({
                json.dumps(cls._plain(entry.decoded)) for entry in written
            }) > 1
        except RecursionError:
            return True

    @classmethod
    def _plain(cls, read: object) -> object:
        """`read` as plain JSON values, each object alone a dict: its name-value pairs, ordered by their spelling."""
        if isinstance(read, tuple):
            pairs = [[name, cls._plain(member)] for name, member in read]
            return {"members": sorted(pairs, key=json.dumps)}
        if isinstance(read, list):
            return [cls._plain(element) for element in read]
        return read

    @classmethod
    def _integer(cls, text: str) -> int | float:
        """The integer `text` spells, or the float it rounds to past the digits `int` converts."""
        try:
            return int(text)
        except ValueError:
            return float(text)

    @classmethod
    def _of(cls, read: object, strings: Iterator[re.Match[str]], depth: int) -> _Json:
        """`read`, taking the tokens of the strings it is written with, names included, from `strings` in order.

        The members of an object up to `depth` objects down are read; any other value only has its tokens taken.
        """
        if isinstance(read, str):
            return cls(read, next(strings).span())
        if not (depth and isinstance(read, tuple)):
            for _ in range(cls._strings(read)):
                next(strings)
            return cls(read)
        members = []
        for name, member in read:
            next(strings)
            members.append((name, cls._of(member, strings, depth - 1)))
        return cls(read, None, tuple(members))

    @classmethod
    def _strings(cls, read: object) -> int:
        """How many strings `read` is written with, names included, counted without recursion however deep it nests."""
        count = 0
        unread = [read]
        while unread:
            held = unread.pop()
            if isinstance(held, tuple):
                count += len(held)
                unread.extend(member for _, member in held)
            elif isinstance(held, list):
                unread.extend(held)
            else:
                count += isinstance(held, str)
        return count


class _Entries:
    """A line's entries grouped by item, read against the `count` delivered; `offset` is where the payload starts."""

    def __init__(self, count: int, offset: int, members: _Members) -> None:
        self._count = count
        self._offset = offset
        self._written: dict[str, list[_Json]] = {}
        for key, entry in members:
            self._written.setdefault(key, []).append(entry)

    def read(self) -> tuple[tuple[Assessment, ...], tuple[_Unscored, ...]]:
        """The valid entries, and each other written item's category, beside its number if delivered.

        A delivered item no key names follows them, its score missing.
        """
        read = [self._assessed(*written) for written in self._written.items()]
        named = {self._position(key) for key in self._written}
        delivered = range(1, self._count + 1)
        read += [(Category.SCORE_MISSING, position) for position in delivered if position not in named]
        kept = tuple(one for one in read if isinstance(one, Assessment))
        return kept, tuple(one for one in read if not isinstance(one, Assessment))

    def _assessed(self, key: str, written: list[_Json]) -> Assessment | _Unscored:
        """The assessment the entries `written` for the item `key` names make, or why they make none."""
        position = self._position(key)
        if position is None:
            return (Category.UNDELIVERED, None)
        if len(written) > 1 and _Json.disagree(written):
            return (Category.CONFLICTING, position)
        unscored = self._unscored(written[0].members)
        if unscored is not None:
            return (unscored, position)
        return self._kept(position, dict(written[0].members))

    def _position(self, key: str) -> int | None:
        """The delivered item `key` names by its number, or None."""
        if _POSITION_RE.fullmatch(key) is None or int(key) > self._count:
            return None
        return int(key)

    def _unscored(self, members: _Members | None) -> Category | None:
        """Why an entry of `members` -- None for no object -- is unscored, or None where it holds both, valid."""
        names = None if members is None else [name for name, _ in members]
        if names is None or sorted(names) != _ACCEPTED:
            return self._unread(names)
        named = dict(members)
        if not Assessment.holds(named[SCORE].decoded):
            return Category.SCORE_INVALID
        explanation = named[EXPLANATION].decoded
        if not (isinstance(explanation, str) and explanation.strip()):
            return Category.EXPLANATION_MISSING
        return None

    def _unread(self, names: list[str] | None) -> Category:
        """Why an entry holding members `names` -- None for no object -- is unscored: a member lacking, or its shape."""
        if names is None or len(names) != len(set(names)):
            return Category.MALFORMED_ENTRY
        if set(names) - set(_MEMBERS):
            return Category.MALFORMED_ENTRY
        return Category.EXPLANATION_MISSING if SCORE in names else Category.SCORE_MISSING

    def _kept(self, position: int, named: dict[str, _Json]) -> Assessment:
        """The assessment of item `position`, its explanation's span counted in the reply, quotes aside."""
        explanation = named[EXPLANATION]
        start, end = (self._offset + edge for edge in explanation.span)
        written_at = (start + 1, end - 1)
        return Assessment(position, named[SCORE].decoded, explanation.decoded, written_at)
