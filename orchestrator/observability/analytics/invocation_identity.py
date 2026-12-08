# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The invocation identity an analytics record names its agent process by, and how a reader takes it back.

One encoding for every record about one process: the `source` of a task
snapshot or an observation diagnostic, and the `invocation` of the run's own
`agent_exit` record and of its optional `agent_trajectory` record. Each field
of the `AgentInvocation` the tracked spawn minted is written whole --
repository, issue, the pinned comment its charge was written on, the workflow
cycle (0 where the record named none, null where it was damaged), the charge's
lifetime ordinal, and the random nonce -- so every record of one process
carries an equal object, and records of two processes differ at least in
their nonce, whatever session id or review round they share.

A reader takes the object back only in the shape written here: exactly those
six fields, the repository and a non-empty nonce as strings, the issue and the
ordinal as whole numbers, the comment and the cycle as whole numbers or null.
Anything else -- no object at all, as on every record an earlier build wrote,
or one with a field missing, added, or of another type -- reads as unknown
(None), never as a partial identity or one inferred from the session id,
round counters, or issue beside it. The shape is checked on the value a reader
is handed: the trajectory viewer hands over the decoded JSONL line, and the
recent-runs read the JSONB value the sync stored, in which Postgres may have
normalized a number the current writer never spells (`1e20` arrives as an
integer), so the two agree on every identity that writer emits rather than on
every hand-edited spelling.

It sits beside the shared `sink` rather than inside any one write package
because three of them write it and two read packages take it back: it names
none of them, and the identity is a type alone here, since naming the agents
package at import would charge every writer and reader for the runner behind
it.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from orchestrator.agents.models import AgentInvocation

REPO = "repo"
ISSUE = "issue"
COMMENT = "comment"
CYCLE = "cycle"
ORDINAL = "ordinal"
NONCE = "nonce"


@dataclass(frozen=True)
class RecordedInvocation:
    """An invocation identity as a record carries it, read back field for field.

    The same six fields, under the same names, as `agents.models.AgentInvocation`,
    which a reader outside the orchestrator process holds no instance of.
    """

    repo: str
    issue: int
    comment: int | None
    cycle: int | None
    ordinal: int
    nonce: str


def invocation_fields(invocation: AgentInvocation | None) -> dict | None:
    """An invocation identity as a record carries it: each field whole, a damaged cycle as null; None for no process.

    None where the result names no process the tracked spawn started, so the
    envelope drops the field rather than writing an identity nobody minted.
    """
    if invocation is None:
        return None
    return {
        REPO: invocation.repo,
        ISSUE: invocation.issue,
        COMMENT: invocation.comment,
        CYCLE: invocation.cycle,
        ORDINAL: invocation.ordinal,
        NONCE: invocation.nonce,
    }


def recorded_invocation(encoded: object) -> RecordedInvocation | None:
    """The identity one record's field holds, or None where it is not in the shape `invocation_fields` writes."""
    if not isinstance(encoded, dict) or encoded.keys() != _READABLE.keys():
        return None
    for name, readable in _READABLE.items():
        if not readable(encoded[name]):
            return None
    return RecordedInvocation(**encoded)


def _text(candidate: object) -> bool:
    return isinstance(candidate, str)


def _nonce(candidate: object) -> bool:
    return isinstance(candidate, str) and bool(candidate)


def _whole(candidate: object) -> bool:
    """Whether a decoded JSON value is a whole number: an int, never a bool JSON spells `true` or `false`."""
    return isinstance(candidate, int) and not isinstance(candidate, bool)


def _whole_or_null(candidate: object) -> bool:
    return candidate is None or _whole(candidate)


# Each field a written identity holds, and what its value has to be for the
# object to read as one: the fields are exactly these, named as written.
_READABLE = MappingProxyType({
    REPO: _text,
    ISSUE: _whole,
    COMMENT: _whole_or_null,
    CYCLE: _whole_or_null,
    ORDINAL: _whole,
    NONCE: _nonce,
})
