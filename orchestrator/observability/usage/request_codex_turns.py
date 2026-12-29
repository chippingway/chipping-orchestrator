# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The turns a Codex native session log opens, which of them an invocation opened, and the turn each usage line settles
in, within the child turn bound.

A root turn abandons every turn still open, since the thread has moved on, so past one a turn an earlier process left
unfinished is never taken for this one's; and a usage line nothing places is settled in none (`UNPLACED`) rather than
guessed into one. The rules are in the "Codex requests" paragraphs behind
`docs/observability.md#usage-parser-orchestratorobservabilityusage`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from orchestrator.observability.usage import request_scan

TURN_ID = "turn_id"


@dataclass(frozen=True)
class Turn:
    """One open turn: its id, the turn it was started from where it is a child, and whether the invocation opened it."""

    turn_id: str | None
    parent_turn_id: str | None
    own: bool

    @property
    def branch(self) -> str | None:
        """The key of the branch its requests are kept under: its id where it is a child, else None, the thread's; an
        `unnamed_child` reads None too, though no branch is its."""
        return None if self.parent_turn_id is None else self.turn_id

    @property
    def unnamed_child(self) -> bool:
        """Whether it is a child turn naming no id, whose requests no branch can be kept under."""
        return self.parent_turn_id is not None and self.turn_id is None

    @property
    def unplaced(self) -> bool:
        """Whether its attribution could not be read: neither root nor child is proven."""
        return self.parent_turn_id == request_scan.REFUSED


# What a usage line settles in where nothing tells which turn is its own.
UNPLACED = Turn(None, None, own=False)


@dataclass
class Records:
    """The turns the usage records since the last `token_count` with an `info` named, which the next one's request
    settled in.

    The CLI writes a request's usage record just before the `token_count` reporting it, while its turn is open, so the
    turn a record names is the one its report belongs to -- unless records naming two turns still open came before one
    report, which leaves it unknown. A record naming a turn closed since tells nothing of the report after it, so only
    the ones naming a turn still open place one.
    """

    named: list[Turn] = field(default_factory=list)
    refused: bool = False

    def note(self, turn: Turn, opened: list[Turn]) -> None:
        """Note a record naming `turn`, among the records before it naming a turn still `opened`."""
        live = [kept for kept in self.named if kept in opened]
        self.named = [*(kept for kept in live if kept != turn), turn]

    def refuse(self) -> None:
        """Note a record naming a turn whose id was refused: nothing tells which turn the report after it settles in."""
        self.refused = True

    def take(self, opened: list[Turn], untracked: bool) -> Turn | None:
        """The turn a `token_count` settles in, the records noted for it spent: the one they named still open, or else
        the one open turn -- `UNPLACED` where they name two still open or one refused, none names one of several open
        turns, a parent and its child included, since any of them could have made the request, or the turns open are
        `untracked`: lost, or past the child turn bound; or where the turn it falls to has no proven parentage.
        """
        live = [turn for turn in self.named if turn in opened]
        unknown = self.refused or untracked or len(live) > 1
        self.named = []
        self.refused = False
        if unknown or (not live and len(opened) > 1):
            return UNPLACED
        innermost = opened[-1] if opened else None
        settled = live[0] if live else innermost
        return UNPLACED if settled is not None and settled.unplaced else settled


@dataclass
class Turns:
    """The turns open as the log is read, the child turns it named, and the root turns the invocation opened.

    `children` maps each child turn named to the turn it was started from, `own_children` the invocation's own among
    them whose parentage is proven, `unclosed` counts the invocation's turns abandoned unfinished, `unnamed` its child
    turns naming no id,
    `refused` its child turns started past the child turn bound, and `uncertain` its turns whose parentage is unproven,
    and `records` correlates usage records with the reports after them. `lost` is whether a line no reading could place
    came since the last root turn opened: it could have opened or closed any turn, so which turns are open is unknown,
    and no usage line is placed in any, nor any line taken for another process's, until a root turn opens; past
    `overflowed`, for the rest of the log.
    """

    limits: request_scan.CollectionLimits
    metadata: request_scan.Metadata
    open: list[Turn] = field(default_factory=list)
    children: dict[str, str] = field(default_factory=dict)
    own_children: set[str] = field(default_factory=set)
    root_turns: int = 0
    unclosed: int = 0
    unnamed: int = 0
    refused: int = 0
    overflowed: bool = False
    intruded: bool = False
    uncertain: int = 0
    lost: bool = False
    records: Records = field(default_factory=Records)

    def start(self, payload: dict[str, Any], own: bool) -> None:
        """Open the turn a `task_started` names: a root turn abandoning every open one, or a child beside them.

        A child turn already open is opened once, however often its start repeats, and one past the child turn bound is
        refused, `overflowed` from there on. The invocation's child of a turn that is none of its own
        still open is another process's, `intruded`, a repeated start included, unless the turns are `lost` or
        `overflowed`, since its parent's own start could be the line no
        reading placed, or its parent a turn the bound refused.
        """
        turn_id = self.metadata.text(payload.get(TURN_ID))
        turn = Turn(turn_id, self._parent(payload), own)
        if turn.parent_turn_id is None:
            self.abandon()
            self.root_turns += own
            self.open = [turn]
            self.lost = False
            return
        parent = self.named(turn.parent_turn_id)
        foreign_parent = parent is None or not parent.own
        untracked = self.lost or self.overflowed
        if own and foreign_parent and not (turn.unplaced or untracked):
            self.intruded = True
        if turn in self.open:
            return
        self.uncertain += own and turn.unplaced
        if self._registered(turn):
            self.open.append(turn)
        else:
            self.overflowed = True
            self.refused += own

    def close(self, payload: dict[str, Any]) -> None:
        """Close the turn a `task_complete` or `turn_aborted` names."""
        turn_id = self.metadata.text(payload.get(TURN_ID))
        if turn_id is not None:
            self.open = [turn for turn in self.open if turn.turn_id != turn_id]

    def current(self, own: bool, turn_id: str | None = None, report: bool = False) -> Turn | None:
        """The turn a usage line settles in: `UNPLACED` where nothing tells which, None where it settles in none open.

        A usage record settles in the open turn it names, noted for the report after it, or, naming none, in the
        innermost open one; a `token_count` (`report`) in the one `Records.take` gives. The invocation opens its own
        turns before it settles anything in them, so its line settling usage in no turn it opened -- none open at all,
        an earlier process's, or one it names that is not open -- is another process's, appended past the count, which
        `intruded` records, unless nothing tells which turn it is.
        """
        settled = _settling(self, turn_id, report)
        if settled is UNPLACED:
            return settled
        if own and (settled is None or not settled.own):
            self.intruded = True
            return None
        if turn_id is not None and settled is not None:
            self.records.note(settled, self.open)
        return settled

    def named(self, turn_id: str | None) -> Turn | None:
        """The open turn naming `turn_id`: the thread's root turn, or a child turn beside it; None where none does."""
        if turn_id is None:
            return None
        opened = [turn for turn in self.open if turn.turn_id == turn_id]
        return opened[0] if opened else None

    def abandon(self) -> None:
        """Count the invocation's turns still open as never closed, and close every open turn."""
        self.unclosed += sum(turn.own for turn in self.open)
        self.open = []

    def _parent(self, payload: dict[str, Any]) -> str | None:
        """The turn a `task_started` names as the one it was started from: None where its attribution names none, and
        `REFUSED` where it is no object or names one no string or too long to keep, a parentage left unproven.
        """
        attribution = payload.get("turn_attribution")
        if attribution is None:
            return None
        if not isinstance(attribution, dict):
            self.metadata.malformed += 1
            return request_scan.REFUSED
        named = attribution.get("parent_turn_id")
        if named is None or named == "":
            return None
        return self.metadata.text(named) or request_scan.REFUSED

    def _registered(self, turn: Turn) -> bool:
        """Note a child turn within the child turn bound; False past it.

        One naming no id is open, but no branch can keep its requests, so the invocation's is counted as unnamed.
        """
        if len(self.open) > self.limits.branches:
            return False
        if turn.turn_id is None:
            self.unnamed += turn.own
            return True
        full = len(self.children) >= self.limits.branches
        if full and turn.turn_id not in self.children:
            return False
        self.children[turn.turn_id] = turn.parent_turn_id
        if turn.own and not turn.unplaced:
            self.own_children.add(turn.turn_id)
        return True


def _settling(turns: Turns, turn_id: str | None, report: bool) -> Turn | None:
    """The turn a usage line names or falls to, before whether the invocation opened it is judged."""
    if turn_id == request_scan.REFUSED:
        turns.records.refuse()
        return UNPLACED
    untracked = turns.lost or turns.overflowed
    if report:
        return turns.records.take(turns.open, untracked)
    if untracked:
        return UNPLACED
    if turn_id is None:
        return turns.open[-1] if turns.open else None
    return turns.named(turn_id)
