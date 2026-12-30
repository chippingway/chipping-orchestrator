# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Retain polling closure evidence and partition family, fanout, and cleanup work.

Deferred closes survive a missing poll result. What the poll routes to
cleanup leaves the family bucket, while a bucket of nothing but blocked and
umbrella walks is exempt from the caps.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from orchestrator.github.issues import (
    CLEANUP_ROUTE_LABELS,
)
from orchestrator.workflow.state import WorkflowLabel

_FAMILY_AWARE_LABELS = frozenset((
    WorkflowLabel.DECOMPOSING, WorkflowLabel.BLOCKED, WorkflowLabel.UMBRELLA,
))

_CAP_EXEMPT_FAMILY_LABELS = frozenset((
    WorkflowLabel.BLOCKED, WorkflowLabel.UMBRELLA,
))

# Every label whose CLOSED issues the sweep yields for cleanup only. Kept as a
# set of the members the sweep publishes so the two cannot drift: a label
# queried there and missing here is a closed issue dispatched to the stage
# handler its label names, which is the one thing the cleanup route exists to
# prevent.
_CLEANUP_ROUTE_LABELS = frozenset(CLEANUP_ROUTE_LABELS)


@dataclass(frozen=True)
class _PollReading:
    """What the poll established about one issue, carried to its worker.

    Neither closed reading is taken off the refetch, since a human who reopens
    the issue ahead of it would have the fresh object answer differently:
    `cleanup_only` is the route a closed late owner or an owed close was put on
    and may not be re-derived out of, and `closed` is what the guard that ends
    a live cycle reads.

    `read_at` is the moment the poll took before it listed the issue
    (`claim_notes.moment`), or `None`: an unscoped close ends the record's
    cycle only where no other poller has held the issue since.

    `lane` is the admission the pass was given, which its refetch may not
    widen; `None` holds the pass to no lane.
    """

    cleanup_only: bool = False
    closed: bool = False
    read_at: int | None = None
    lane: str | None = None


# The default reading: no close, no moment, and no lane.
_POLLED_OPEN = _PollReading()

# The two admissions a refetch may not leave: a fan-out pass may not reach a
# family-aware stage, and a capacity-exempt family bucket's may reach only the
# dependency walks it was exempted for.
_FANOUT_LANE = "fanout"
_WALK_LANE = "walk"


@dataclass(frozen=True)
class _PollablePartition:
    """Family / fanout split of one repo's pollable issues for a single tick.

    ``family_numbers`` and ``family_labels`` are index-aligned so the
    cap-exempt decision (`_family_bucket_cap_exempt`) can read each
    family-aware issue's workflow label. ``fanout_closed`` is the subset of
    ``fanout_numbers`` this poll read closed or an earlier close is owed on,
    submitted cap-exempt; ``family_closed`` is what of ``family_numbers`` it
    read closed, there only when a label could not be read. ``read_at`` is the
    moment the poll took before it listed any of them.
    """
    family_numbers: list[int]
    family_labels: list[str | None]
    fanout_numbers: list[int]
    fanout_closed: set[int]
    cleanup_numbers: set[int] = field(default_factory=set)
    read_at: int | None = None
    family_closed: set[int] = field(default_factory=set)

    def reading(self, issue_number: int, *, exempt: bool = False) -> _PollReading:
        """What the poll established about one issue; `exempt` is a family bucket admitted with no slot."""
        lane = _FANOUT_LANE
        if issue_number in self.family_numbers:
            lane = _WALK_LANE if exempt else None
        return _PollReading(
            cleanup_only=issue_number in self.cleanup_numbers,
            closed=issue_number in self.fanout_closed or issue_number in self.family_closed,
            read_at=self.read_at,
            lane=lane,
        )


@dataclass
class _PollablePartitionBuilder:
    """Sorts one tick's issues, with the held observations overriding it.

    ``deferred`` is the set an earlier tick observed closed and no pass has
    settled, and it decides an issue's route ahead of this poll's label and
    closed readings: fan-out, cap-exempt, and cleanup-only.
    """

    family_numbers: list[int] = field(default_factory=list)
    family_labels: list[str | None] = field(default_factory=list)
    fanout_numbers: list[int] = field(default_factory=list)
    fanout_closed: set[int] = field(default_factory=set)
    cleanup_numbers: set[int] = field(default_factory=set)
    read_at: int | None = None
    deferred: frozenset[int] = frozenset()
    family_closed: set[int] = field(default_factory=set)

    yielded: set[int] = field(default_factory=set)

    def owed(self, issue_number: int) -> bool:
        """Whether an earlier poll's held observation decides this route."""
        return issue_number in self.deferred

    def add(self, issue_number: int, label: str | None, closed: bool) -> None:
        owed = self.owed(issue_number)
        self.yielded.add(issue_number)
        if not owed and _drains_in_family_bucket(label, closed):
            self.family_numbers.append(issue_number)
            self.family_labels.append(label)
            if closed:
                self.family_closed.add(issue_number)
            return
        self.fanout_numbers.append(issue_number)
        if closed or owed:
            self.fanout_closed.add(issue_number)
        if owed or (closed and label in _CLEANUP_ROUTE_LABELS):
            self.cleanup_numbers.add(issue_number)

    def add_unyielded(self) -> None:
        """Add, by number, every held observation this enumeration never reached."""
        for owed in sorted(self.deferred - self.yielded):
            self.add(owed, None, True)

    def build(self) -> _PollablePartition:
        return _PollablePartition(
            self.family_numbers,
            self.family_labels,
            self.fanout_numbers,
            self.fanout_closed,
            self.cleanup_numbers,
            self.read_at,
            self.family_closed,
        )


def _drains_in_family_bucket(label: str | None, closed: bool) -> bool:
    """Whether this issue belongs in the serialized, all-or-nothing bucket.

    Every family-aware label does, and the unlabeled state, save a CLOSED issue
    on a cleanup-swept label: the sweep it runs spawns nothing, and the bucket
    would tie its cap exemption to whatever else landed there.
    """
    if closed and label in _CLEANUP_ROUTE_LABELS:
        return False
    return label is None or label in _FAMILY_AWARE_LABELS


def _family_bucket_cap_exempt(family_labels: list[str | None]) -> bool:
    """True when a family bucket may skip the per-repo / global caps.

    Only where every issue in it runs a handler that spawns no agent
    (``_CAP_EXEMPT_FAMILY_LABELS``). Why such a bucket may not wait on the caps
    is in `docs/configuration.md#parallel-processing`.
    """
    return all(lbl in _CAP_EXEMPT_FAMILY_LABELS for lbl in family_labels)
