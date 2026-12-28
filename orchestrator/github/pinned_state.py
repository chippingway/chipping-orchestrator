# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pinned durable-state model.

`PinnedState` is one issue's record and the identity of the comment carrying
it, `last_synced` the record that comment carried when a state last read or
wrote it, `AdmissionStatus` what admission made of that comment, and
`PinnedEdit` what a strict rewrite of it came to. The model reads nothing from
PyGithub or from the rest of `orchestrator.github`: how the comment is spelled
is the wire format's (`pinned_wire_format`), and how one is authenticated and
admitted is admission's (`pinned_admission`).
"""
from __future__ import annotations

import copy
import enum
import json
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any

from orchestrator.typed_values import pinned_keys as _pinned_keys

SUPPORTED_SCHEMA_VERSION = 1
SCHEMA_VERSION_KEY = "schema_version"

# How each container a decoder builds lists its members, each behind the place
# it is held at: a dict's key, a list's index.
_MEMBERS = MappingProxyType({dict: dict.items, list: enumerate})


class AdmissionStatus(enum.Enum):
    """The outcome of admitting an issue comment candidate as pinned state.

    NO_COMMENT: No comment carrying authentic state markers authored by the
    trusted account was found.
    SUPPORTED: An authenticated comment carrying a valid object with integer
    schema_version equal to 1.
    UNSUPPORTED: An authenticated comment carrying an object, but with missing,
    non-integer, or unsupported schema_version.
    MALFORMED: An authenticated comment whose payload will not parse as JSON or
    parses into a non-object (array, scalar, null).
    """

    NO_COMMENT = "no_comment"
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    MALFORMED = "malformed"

    @classmethod
    def of(cls, *, parsed: bool, supported: bool) -> AdmissionStatus:
        """What a reading was admitted as by its two flags, where whoever built it does not say.

        A state built in memory is a supported one, and a stand-in for a
        comment that would not parse is a malformed one.
        """
        if supported:
            return cls.SUPPORTED
        return cls.UNSUPPORTED if parsed else cls.MALFORMED


class PinnedEdit(enum.Enum):
    """What a strict rewrite of the pinned comment came to.

    Only EDITED says the comment now carries the body sent, and only
    UNCONFIRMED says a request went out that may or may not have landed:
    GitHub's comment edit is a whole-body PATCH with no condition on what it
    replaces, so a response that never came back, or came back carrying
    another body, leaves the record reading either way. The others were
    answered before anything was sent, so the comment is exactly as it was.
    """

    EDITED = "edited"
    # The thread could not be walked to the comment.
    UNREAD = "unread"
    # No comment carries the id, or the one that does is no longer an
    # authenticated, state-only comment.
    MISSING = "missing"
    # The comment no longer reads as the payload the rewrite was derived over,
    # or no longer parses at all.
    MOVED = "moved"
    # The issue's record parses and is refused admission -- the comment named,
    # or an authenticated one ahead of it that every reader takes instead; one
    # that will not parse is MOVED -- or the state the rewrite would write is
    # one the next reading would refuse.
    UNSUPPORTED = "unsupported"
    # The caller's question, asked behind the walk and immediately before the
    # edit (`edit_questions`), answered that the edit no longer stands.
    HELD = "held"
    UNCONFIRMED = "unconfirmed"

    @classmethod
    def unsent(cls, reading: PinnedState | None, over: dict) -> PinnedEdit | None:
        """What a rewrite over the comment its walk read as `reading` answers unsent; None where it may go on."""
        if reading is None:
            return cls.MISSING
        if not reading.reads_as(over):
            return cls.UNSUPPORTED if reading.parsed and not reading.supported else cls.MOVED
        return None


@dataclass(kw_only=True)
class PinnedState:
    """Pinned comment identity and mutable workflow state payload.

    ``state_data`` is the payload: the one constructor keyword it is passed as
    and the one attribute every reader and writer reaches it through.

    ``parsed`` is whether the payload this carries came out of the comment or
    stood in for one that would not parse, and ``supported`` whether the
    comment's record was admitted at all -- false for that stand-in and for a
    record that parses under a version other than the supported one, and
    false for any state built as unparsed, whatever it is told, so a stand-in
    is refused wherever it was built. They are fields of their own because the stand-in is indistinguishable from the
    real thing: a refused comment reads back as ``{}``, which is exactly what
    an issue the orchestrator has not recorded anything for reads back as.
    Nothing replaces it -- neither writer lays a state over a refused comment
    or posts one beside it, so the comment stays as it stands -- and a caller
    DECIDING on the absence of a recorded branch or pull request would be
    deciding on a record it never read. ``admission_status``,
    ``found_version``, ``supported_version``, ``refusal_reason``,
    ``issue_number``, and ``repo_slug`` are what a caller reports such a
    refusal with, locally.

    ``synced`` is what the comment carried the last time this state was read
    from it or written over it, spelled as its JSON spells it so nothing
    staged on ``state_data`` moves it, and None for a state built in memory. It is not a field of the record and
    takes no part in comparing two states: it is what a guarded commit is
    captured over, so the changes a tick staged between two writes ride the
    next one while every field another writer moved meanwhile is kept as that
    writer left it.

    ``withheld`` is set on a state a guarded commit taken through
    `workflow/engine/report_commits.py` did not land over -- the developer
    report's, a validating reviewer round's, a change request's handoff and
    its recovery's, an approval tail's, a landed base rewrite's finish's, an
    auto-rebase attempt's checkpoint -- a park, or a recovery's clear or
    record of a gate's hold -- or a final-docs pass's completion, or the
    invalidation or hold that withholds a no-change one, or an in_review ready
    ping's arming or settlement, or a developer completion's transfer --
    one refused over a comment that moved, or one sent and never confirmed --
    on one whose report post or re-read left its transaction owed over a
    comment another road wrote meanwhile, and on an approval tail's whose records the comment moved: the
    comment is not, or may not be, what the state
    was decided on, so the whole-state writer writes nothing for it rather
    than put back everything another road wrote since. Any such commit that
    lands clears it. A developer completion's capture or retirement sent and
    never confirmed withholds a state too (`workflow/engine/completion_commits.py`),
    and so does any answer over a comment that no longer reads as the state
    was read; one that lands clears nothing: it owns one field, and the state
    may still be stale in every other. A decomposer manifest correction's
    writes withhold a state alike (`workflow/stages/decomposition/correction_commits.py`).
    """

    comment_id: int | None = None
    state_data: dict = field(default_factory=dict)
    parsed: bool = True
    supported: bool = True
    # Left unset, the status the two flags above admit the reading as.
    admission_status: AdmissionStatus | None = None
    found_version: Any = None
    supported_version: int = SUPPORTED_SCHEMA_VERSION
    refusal_reason: str | None = None
    issue_number: int | None = None
    repo_slug: str | None = None

    def __post_init__(self) -> None:
        self.supported = self.parsed and self.supported
        if self.admission_status is None:
            self.admission_status = AdmissionStatus.of(parsed=self.parsed, supported=self.supported)
        self.synced: str | None = None
        self.withheld = False

    def carries(self, key: str) -> bool:
        """Whether this comment has the field at all, whatever it holds.

        Presence rather than value, and the two are different questions. A
        reader deciding what a field MEANS reads it fail-closed, so a value
        nothing can act on comes back as an absence -- which is right there
        and wrong for a reader asking whether the record CLAIMS something. An
        issue that never wrote a field and one whose field a hand edit
        truncated are the same absence to the first reader and opposite
        answers to the second.

        The payload is JSON, so a field can be present and `null`: an older
        binary writing a value this one reads as nothing, or a hand edit.
        Asked as a value that would read as absent, which is why the key is
        what this looks for.
        """
        return key in self.state_data

    def reads_as(self, state_data: dict) -> bool:
        """Whether this reading parsed into exactly `state_data`, as the comment's JSON spells both.

        Spelled rather than compared as Python values, which call `true`
        equal to `1` and `1.0` equal to `1` at any depth: each of those is a
        different record to the reader that decides on it.
        """
        if not (self.supported and self.parsed):
            return False
        spelled = json.dumps(self.state_data, sort_keys=True)
        return spelled == json.dumps(state_data, sort_keys=True)

    def get(self, key: str, default: Any = None) -> Any:
        """Return a workflow-state field or its default."""
        return self.state_data.get(key, default)

    def set(self, key: str, state_value: Any) -> None:
        """Set one workflow-state field."""
        self.state_data[key] = state_value

    def clear_park(self) -> None:
        """Take down whatever park this state records: `awaiting_human` False, and `park_reason` None.

        Both keys are written even where the record carried neither. What else
        a park staged -- its watermark, a notice it owes -- stays as it stands.
        """
        self.set(_pinned_keys.AWAITING_HUMAN, False)
        self.set(_pinned_keys.PARK_REASON, None)

    def copied(self, state_data: dict | None = None) -> PinnedState:
        """A new state carrying every field this one declares but its payload, over `state_data`.

        `state_data` is taken as given; left None, the copy carries a deep
        copy of this state's own payload, however deep that nests, so nothing
        staged on either reaches the other. ``synced`` and ``withheld`` are a
        new state's -- None and False -- whatever this one holds.
        """
        if state_data is None:
            state_data = _deep_copied(self.state_data)
        return replace(self, state_data=state_data)


def last_synced(state: PinnedState) -> dict:
    """The record `state`'s comment carried when it was last read or written, nothing staged since.

    A fresh dict parsed from ``synced``; for a state nothing was read into,
    its own payload itself, not a copy.
    """
    return state.state_data if state.synced is None else json.loads(state.synced)


def _deep_copied(payload: dict) -> dict:
    """A copy of `payload` sharing no dict or list with it, however deep an admitted record nests.

    Dicts and lists are copied a level at a time off a worklist, since
    `copy.deepcopy` recurses twice a level and so overflows at half the
    nesting the reader admits (`pinned_admission.PinnedAdmission.spellable`).
    One the payload holds twice is copied once. Any other value -- a tuple,
    one staged and not yet spelled -- is `copy.deepcopy`'s.
    """
    top = [payload]
    copies: dict[int, Any] = {}
    unplaced = [(top, 0, payload)]
    while unplaced:
        held = unplaced.pop()
        unplaced.extend(_placed(*held, copies))
    return top[0]


def _placed(
    holder: Any, place: Any, member: Any, copies: dict[int, Any],
) -> list[tuple]:
    """Put the copy of `member` at `place` in `holder`, and list what that copy still holds uncopied.

    A dict or a list is copied one level deep, and each member it holds comes
    back as the holder, place, and member this is to be called with next.
    `copies` is every such copy made so far, by the id of what it copies.
    """
    members = _MEMBERS.get(type(member))
    if members is None:
        holder[place] = copy.deepcopy(member)
        return []
    known = copies.get(id(member))
    if known is not None:
        holder[place] = known
        return []
    copied = member.copy()
    copies[id(member)] = copied
    holder[place] = copied
    return [(copied, *held) for held in members(member)]
