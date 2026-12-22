# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The history a Codex native session log's reports leave on each branch -- the thread's, or a child turn's own: the
model in effect, the last running sum, the floor beneath it, and the usage records awaiting a report, held to their
retention bounds. `request_codex_fold`'s pass moves it line by line, and `request_codex_settlement` reads it to settle
each `token_count`; both import it, and the dependency between them runs one way: the pass imports the settlement,
which imports nothing from the pass.
"""

from __future__ import annotations

from collections import Counter, deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import chain, islice
from operator import delitem
from types import MappingProxyType
from typing import Final, Literal, NamedTuple

from orchestrator.observability.usage import request_coverage as coverage, request_models, request_scan
from orchestrator.observability.usage.request_codex_counters import Counters
from orchestrator.observability.usage.request_normalization import Reading

# A counter's reading in a running sum of nothing at all, and in one that reports no count of it.
_ZERO = Reading.of(0)
_UNKNOWN = Reading()
_PENDING: Final = "pending"
# Whether a record's counters are consistent with a report's request usage.
_Agrees = Callable[[Counters | None], bool]


class RecordMatch(NamedTuple):
    """The record a report answers on its branch. Unkept records have only a count and are answered in order."""

    queue: Literal["pending", "unkept", "earlier"]
    index: int = 0


@dataclass
class Outstanding:
    """One branch's usage records no report has answered yet: only a later report of the branch itself whose running
    sum rises past its floor answers one, since a report of another branch establishes nothing of this one's records.

    `earlier` holds the counters of the earlier invocations' records written on it, in the order the log holds them,
    and `pending` the invocation's own: requests settled that no `token_count` has reported, the sum lagging them until
    one does -- `unkept` counting the ones after them kept past the request bound, whose counters are not. So two
    records before a single report leave one unanswered, and the sum behind it.
    """

    earlier: list[Counters | None] = field(default_factory=list)
    pending: deque[Counters | None] = field(default_factory=deque)
    unkept: int = 0

    @property
    def awaiting(self) -> int:
        """How many of the invocation's records still await a report, with their counters or without."""
        return len(self.pending) + self.unkept

    def match(self, agrees: _Agrees, limit: int) -> RecordMatch | None:
        """The record a report whose usage `agrees` with it answers: the first such pending record within `limit`,
        then an unkept one, then the first such record of an earlier run.
        """
        for place, pending in enumerate(islice(self.pending, limit)):
            if agrees(pending):
                return RecordMatch(_PENDING, place)
        if self.unkept:
            return RecordMatch("unkept")
        for index, earlier in enumerate(self.earlier):
            if agrees(earlier):
                return RecordMatch("earlier", index)
        return None

    def recorded(self, record: RecordMatch | None) -> bool:
        """Whether `record` is the first pending record, kept with its counters."""
        return record == RecordMatch(_PENDING) and self.pending[0] is not None

    def keep(self, counters: Counters | None, full: bool) -> bool:
        """Keep one of the invocation's records, without its counters where the request bound is `full` or one before
        it on this branch already is; whether it was kept without them.
        """
        overflowing = self.unkept > 0 or full
        self.unkept += overflowing
        if not overflowing:
            self.pending.append(counters)
        return overflowing

    def remember(self, counters: Counters | None) -> None:
        """Keep an earlier invocation's record, with its counters, behind the ones before it."""
        self.earlier.append(counters)

    def drop(self, record: RecordMatch) -> None:
        """Remove the record a report answered."""
        if record.queue == _PENDING:
            delitem(self.pending, record.index)
        elif record.queue == "unkept":
            self.unkept -= 1
        else:
            self.earlier.pop(record.index)


@dataclass
class Branch:
    """One branch's history as the log is read: the model in effect, its last running sum, the floor beneath it, and
    the usage records on it awaiting a report.

    `compacted` is whether a compaction followed that sum, after which the CLI reports a context estimate repeating
    it. `floor` is the least each counter of its running sum is established to hold, as `hold` keeps it, an earlier
    invocation's reports included. `last_own` is the request usage its last report gave, which a repeat of it gives
    again. `reported` is whether it took any report at all, an earlier invocation's included -- one naming no running
    sum, or whose `info` is no object, as much as one whose sum it kept -- which another branch's report could repeat.
    """

    model: str | None = None
    running: Counters | None = None
    reported: bool = False
    position: int | None = None
    proven: bool = True
    unread_at: int = 0
    floor: dict[str, int] = field(default_factory=dict)
    compacted: bool = False
    last_own: Counters | None = None
    outstanding: Outstanding = field(default_factory=Outstanding)

    def contradicted_by(self, repeated: Counters | None) -> bool:
        """Whether a repeat of its last report gives request usage that report did not.

        The context estimate after a compaction repeats the sum with usage of its own, so a compaction since sets
        nothing to compare against, and nor does the boundary or a reset, where `last_own` is cleared.
        """
        if repeated is None or self.last_own is None or self.compacted:
            return False
        return repeated.readings != self.last_own.readings

    def proven_at(self, unread_lines: int) -> bool:
        """Whether its last running sum is the last it reported: no line since then could have been another."""
        return self.proven and unread_lines == self.unread_at

    def note_report(self) -> None:
        """Note that it took a report, whatever the report carries: one a report of another branch could repeat."""
        self.reported = True

    def advance(
        self,
        running: Counters,
        own: Counters | None,
        position: int,
        unread_lines: int,
        gained: Counters | None = None,
    ) -> None:
        """Move the branch on to a running sum it just reported beside request usage `own`, and the request it proved,
        `gained`, if any.

        The sum is held to its floor first, the request `own` gives included.
        """
        self.last_own = own
        self.hold(running, own, gained)
        self.running = running
        self.position = position
        self.unread_at = unread_lines
        self.compacted = False

    def hold(
        self,
        running: Counters,
        reported: Counters | None,
        gained: Counters | None = None,
        estimate: bool = False,
    ) -> None:
        """Hold the floor to a running sum the branch reported, a repeat of its last included, and judge the sum by it.

        Each counter is held at the count the sum gives, never below the floor, or, where it gives none, at the floor
        and the count of the request proved beside it, `gained` -- and, proved or not, at no less than the count of the
        request `reported` beside it, which the sum holds however often it was counted -- but for the context estimate
        the CLI follows a compaction with, moving its total alone, `estimate`, which is no request. A sum never shrinks,
        so one holding less of a counter than that floor contradicts the reports before it, an earlier invocation's as
        much as this one's, or its own: the branch is left unproven, and no report is proven to advance it, nor a
        baseline kept at it, until one has reported where it stands. The floor is the whole number its reports add up
        to, compared as it is rather than read again as a reported count, so one grown past the digits a count may have
        still holds the sum.
        """
        proved = MappingProxyType({}) if gained is None else gained.readings
        held = (
            MappingProxyType({})
            if reported is None or (estimate and self.compacted)
            else reported.readings
        )
        self.floor.update({
            counter: self.floor.get(counter, 0) + (reading.count or 0)
            for counter, reading in proved.items()
            if reading.known and not running.readings.get(counter, _UNKNOWN).known
        })
        for part in (running.readings, held):
            self.floor.update({
                counter: max(self.floor.get(counter, 0), reading.count or 0)
                for counter, reading in part.items()
                if reading.known
            })
        self.proven = not any(
            self.floor.get(counter, 0) > (reading.count or 0)
            for counter, reading in running.readings.items()
            if reading.known
        )

    def lose_track(self, models: bool = False) -> None:
        """Leave its last running sum unproven: a report it could not read, or one no reading could place, may have
        moved it on. With `models`, its model is unknown too, since that line may have been a `turn_context`.
        """
        self.proven = False
        if models:
            self.model = request_scan.REFUSED

    def run_on(self, model: str | None) -> None:
        """Run on the model a `turn_context` of its own names, or on none this log establishes where it names none."""
        self.model = model or request_scan.REFUSED


@dataclass
class Thread(Branch):
    """The thread's branch, the one alone that crosses the invocation boundary, compacts, and resets.

    `opening` is the running sum the invocation began from -- none, for nothing at all -- where `reconcilable` holds
    that it is known.
    """

    opening: Counters | None = None
    reconcilable: bool = False

    def cross(self, left_behind: bool, unread_lines: int) -> bool:
        """Cross into the invocation, which no repeat of an earlier report's request usage does: whether its last
        running sum is the one the invocation began from, which a record `left_behind` leaves unproven.
        """
        self.last_own = None
        if left_behind:
            self.proven = False
            return False
        self.reconcilable = self.proven_at(unread_lines)
        self.opening = self.running
        return self.reconcilable

    def compact(self) -> None:
        """Note a compaction past its last running sum, which the CLI follows with a context estimate repeating it."""
        self.compacted = True

    def reset(self) -> None:
        """Roll back past its last report: a boundary no repeat of an earlier report crosses."""
        self.last_own = None

    def unreconciled(self, samples: Sequence[request_models.RequestObservation]) -> bool:
        """Whether the invocation's requests kept on the thread fail to add up to what its last running sum advanced
        past the one it began from, on every counter all of them, and both sums, report a count of.

        Only a known opening is reconciled, and only with no gap beside it, so a resumed run's broader total is never
        forced to match requests the collection already says it missed.
        """
        if not self.reconcilable or self.running is None:
            return False
        kept = [sample.raw for sample in samples if sample.identity.parent_turn_id is None]
        readings = self.running.readings.items()
        return any(self._disagrees(counter, reading, kept) for counter, reading in readings)

    def _disagrees(self, counter: str, reading: Reading, kept: Sequence[Mapping[str, int]]) -> bool:
        """Whether the requests kept, every one reporting `counter`, add up to other than the running sum's move."""
        if self.opening is None:
            before = _ZERO
        else:
            before = self.opening.readings.get(counter, _UNKNOWN)
        counts = [raw.get(counter) for raw in kept]
        if not (reading.known and before.known) or None in counts:
            return False
        moved = sum(count or 0 for count in counts)
        return (before.count or 0) + moved != reading.count


class Rivals(NamedTuple):
    """What the other branches, and no branch, hold that a report of one branch could be coming late from."""

    others: tuple[Branch, ...]
    every: tuple[Branch, ...]
    unplaced: Sequence[Counters | None]
    bound: int

    def reported(self) -> bool:
        """Whether another branch took any report, which a report of this one could repeat."""
        return any(other.reported for other in self.others)

    def unbounded(self) -> bool:
        """Whether the other branches hold a record no search rules out, since past the bound one could match any."""
        if any(other.outstanding.unkept for other in self.others):
            return True
        retained = sum(len(other.outstanding.pending) for other in self.others)
        return retained > self.bound

    def records(self) -> Iterator[Counters | None]:
        """Every record a late report could answer: other branches' pending ones, then the earlier invocations'."""
        pending = chain.from_iterable(other.outstanding.pending for other in self.others)
        earlier = chain.from_iterable(branch.outstanding.earlier for branch in self.every)
        return chain(pending, self.unplaced, earlier)


@dataclass
class History:
    """Every branch's history, opened within the branch bound, and the usage records awaiting a report across them.

    `unplaced` holds the counters of the earlier invocations' records no branch was placed for, which no report can be
    shown to answer, so they are never answered, and `held` counts those and the earlier ones branches await a report
    of, as `recorded` counts the invocation's own records kept with their counters. While an earlier one is left, a
    report coming late could settle in whatever turn is open, so no report of the invocation's giving counters it could
    repeat is proven new, on any branch. `lost` is whether a report no reading could place went by, so a branch opened
    after it is opened unproven, since that report could be one its first repeats.
    """

    scan: request_scan.EventScan
    thread: Thread = field(default_factory=Thread)
    branches: dict[str | None, Branch] = field(init=False)
    unplaced: list[Counters | None] = field(default_factory=list)
    held: int = 0
    recorded: int = 0
    lost: bool = False

    def __post_init__(self) -> None:
        """The thread's branch is open from the first line."""
        self.branches = {None: self.thread}

    def branch(self, key: str | None) -> Branch | None:
        """The history of the branch `key` names, opened on first use within the branch bound."""
        full = len(self.branches) > self.scan.limits.branches
        if full and key not in self.branches:
            return None
        return self.branches.setdefault(key, Branch(proven=not self.lost))

    def cross(self) -> bool:
        """Cross the thread into the invocation: whether its last running sum is the baseline the invocation began from.

        A record the earlier lines left that no report answered, on any branch or on none, leaves it behind, nothing at
        all included, so no report of the invocation's is proven to advance it until one has reported where it stands
        and none of those records is left to answer. A last sum below an earlier one contradicts it, and is none either.
        """
        left_behind = bool(self.held or self.unplaced)
        return self.thread.cross(left_behind, self.scan.unread_lines)

    def lose_track(self, models: bool = False) -> None:
        """Leave every branch's last running sum unproven, and every one opened after it: a report no reading could
        place may have moved one on, and settles in whatever turn is open by then. With `models`, every branch's model
        is unknown too.
        """
        self.lost = True
        for branch in self.branches.values():
            branch.lose_track(models)

    def hold(
        self,
        branch: Branch | None,
        own: bool,
        counters: Counters | None,
        gaps: Counter[str],
    ) -> None:
        """Leave a usage record awaiting a report, with its `counters`.

        The invocation's own is kept on its `branch`, where it has one, within the request bound: past it, and behind
        one past it on the same branch, a record is counted without its counters, a `correlation-limit` gap in `gaps`,
        so it still awaits a report; one in a turn no branch is kept for is a gap already, or the report after it is.
        An earlier invocation's is kept on its branch, or among the ones placed on no branch, within the branch bound:
        no more of those are told apart than branches are, and past it one record ruling nothing out stands, on no
        branch, for every one dropped, so no report of the invocation's is proven new.
        """
        limits = self.scan.limits
        if own and branch is not None:
            overflowing = branch.outstanding.keep(counters, self.recorded >= limits.tracked_steps)
            gaps[coverage.CORRELATION_LIMIT] += overflowing
            self.recorded += not overflowing
            return
        if own:
            return
        if self.held < limits.branches:
            if branch is None:
                self.unplaced.append(counters)
            else:
                branch.outstanding.remember(counters)
            self.held += 1
        elif None not in self.unplaced:
            self.unplaced.append(None)

    def consume(self, branch: Branch, record: RecordMatch | None) -> None:
        """Remove the record a report answered on `branch` and release its place in its retention bound."""
        if record is None:
            return
        branch.outstanding.drop(record)
        if record.queue == _PENDING:
            self.recorded -= 1
        elif record.queue == "earlier":
            self.held -= 1

    def rivals(self, branch: Branch) -> Rivals:
        """What a report of `branch` could be coming late from, elsewhere than its own pending records."""
        every = tuple(self.branches.values())
        others = tuple(other for other in every if other is not branch)
        return Rivals(others, every, self.unplaced, self.scan.limits.branches)
