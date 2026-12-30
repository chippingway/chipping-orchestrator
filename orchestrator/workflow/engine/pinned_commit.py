# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The guarded commit of an issue's pinned state.

The pinned comment carries an issue's workflow state in one body, and GitHub's edit of
it replaces that whole body with no condition on what it replaces. A writer that
rewrites the record from the state it read at the start of a tick puts back,
over every field another road wrote since, the value it read then -- a usage
total, a watermark, another domain's settled record -- and nothing on the
comment afterwards says that happened.

So a guarded commit is never written from the caller's state. What the caller
changed is told by the difference between its staged state and the reading it
captured (`pinned_commit_models.PinnedCommit`), and only that, or what a
transformation the caller supplies makes of a field, is laid over a fresh
reading. A field staged equal to the capture is therefore no change: where no
transformation decides it, it keeps whatever the fresh reading carries, and one
that has to land exactly belongs among the prerequisites too.

A refusal writes nothing and touches nothing the caller holds: the staged state
is only read, and a transformation is handed copies. An edit that went out and
was never confirmed is UNCONFIRMED, neither committed nor refused.

What refuses a commit, and how a fresh reading and the caller's moves are
joined, are in `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Any

from github.Issue import Issue

from orchestrator.github import pinned_admission as _pinned_admission, pinned_wire_format as _pinned_wire_format
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedEdit, PinnedState
from orchestrator.workflow.engine import pinned_commit_models as _models

log = logging.getLogger("orchestrator.workflow")

# What an edit that went out is reported as.
_LANDED = MappingProxyType({
    PinnedEdit.EDITED: _models.CommitStatus.COMMITTED,
    PinnedEdit.UNCONFIRMED: _models.CommitStatus.UNCONFIRMED,
})

# What an edit refused before anything was sent is refused as.
_UNSENT = MappingProxyType({
    PinnedEdit.UNREAD: _models.CommitRefusal.UNREADABLE,
    PinnedEdit.MISSING: _models.CommitRefusal.REPLACED,
    PinnedEdit.MOVED: _models.CommitRefusal.MOVED,
    PinnedEdit.UNSUPPORTED: _models.CommitRefusal.UNSUPPORTED,
    PinnedEdit.HELD: _models.CommitRefusal.MOVED_BEHIND,
})

_NO_TRANSFORMS: Mapping[str, _models.Transform] = MappingProxyType({})


def prepare(
    gh: GitHubClient,
    issue: Issue,
    guard: _models.PinnedCommit,
    staged: Mapping[str, Any],
    derived: Mapping[str, _models.Transform] = _NO_TRANSFORMS,
) -> _models.CommitOutcome:
    """The candidate a commit would land now, measured and written nowhere; or why it would be refused.

    Asked ahead of an external effect that depends on the record being
    written -- a comment posted, a label moved -- so the effect is not made
    for a record already refused. A PREPARED answer licenses nothing
    past the requests that follow it: `commit` derives everything again.
    """
    change = _Change.of(guard, staged, derived)
    fresh = _fresh(gh, issue, change)
    if isinstance(fresh, _models.CommitOutcome):
        return fresh
    return change.over(issue, fresh)


def commit(
    gh: GitHubClient,
    issue: Issue,
    guard: _models.PinnedCommit,
    staged: Mapping[str, Any],
    derived: Mapping[str, _models.Transform] = _NO_TRANSFORMS,
) -> _models.CommitOutcome:
    """Derive the candidate over a fresh reading and rewrite the pinned comment with it in place.

    `staged` is the caller's state as it would have written it, and `derived`
    the transformations for the owned fields whose value is decided over the
    fresh one. A candidate the comment already reads as is COMMITTED with
    nothing sent. Every refusal sends nothing, and `CommitRefusal` says what
    each means.
    """
    change = _Change.of(guard, staged, derived)
    fresh = _fresh(gh, issue, change)
    if isinstance(fresh, _models.CommitOutcome):
        return fresh
    prepared = change.over(issue, fresh)
    if prepared.status is not _models.CommitStatus.PREPARED:
        return prepared
    if fresh.reads_as(prepared.reading.state_data):
        return replace(prepared, status=_models.CommitStatus.COMMITTED)
    edit = gh.edit_pinned_state(issue, prepared.reading, over=fresh.state_data)
    refusal = _UNSENT.get(edit)
    if refusal is not None:
        return _refused(issue, refusal)
    return replace(prepared, status=_LANDED[edit])


def reread(
    gh: GitHubClient, issue: Issue, guard: _models.PinnedCommit,
) -> PinnedState | _models.CommitOutcome:
    """The comment `guard` was captured from, read afresh, or why it cannot be; nothing staged or written.

    Refused as `commit` refuses a reading. The prerequisites are left to
    the caller to hold the reading to (`PinnedCommit.moved`), since a domain
    may still have a write of its own to lay over a reading on which one
    moved; `commit` holds the comment to every one of them again whatever
    this answered.
    """
    return _fresh(gh, issue, _Change(guard, guard.read, _NO_TRANSFORMS))


def takes_in(
    state: PinnedState,
    reading: Mapping[str, Any],
    fields: Iterable[str] | None = None,
) -> None:
    """Remember `state`'s comment as carrying each of `fields` as `reading` spells it.

    For a road that has just laid those fields of a fresh reading, or of what a
    commit landed, over a tick's state. Counted from the reading the tick last
    synced with instead, each would read as a move the tick made itself: a
    commit would carry it as the tick's own, write back a total another road
    counted as one the tick decided, and refuse a record the tick decided on
    as one that moved under it. A state nothing was read into has no such
    reading to advance. `fields` None is the whole reading, for a road that
    has just replaced the state with what a commit landed: the state now holds
    the comment exactly as `reading` spells it.
    """
    if fields is None:
        state.synced = json.dumps(reading, sort_keys=True)
        return
    if state.synced is None:
        return
    synced = json.loads(state.synced)
    for field in fields:
        synced.pop(field, None)
        held = reading.get(field, _models.ABSENT)
        if held is not _models.ABSENT:
            synced[field] = held
    state.synced = json.dumps(synced, sort_keys=True)


@dataclass(frozen=True)
class _Change:
    """What one commit asks of the comment: its guard, the state staged, and the fields derived."""

    guard: _models.PinnedCommit
    # The staged state, as the comment's JSON would spell each field.
    staged: Mapping[str, str]
    derived: Mapping[str, _models.Transform]
    # False where the staged state carries a value no reading takes: none of
    # it was spelled, and the change stands for no write but its refusal.
    spellable: bool = True

    @classmethod
    def of(
        cls,
        guard: _models.PinnedCommit,
        staged: Mapping[str, Any],
        derived: Mapping[str, _models.Transform],
    ) -> _Change:
        """The change `staged` and `derived` make over `guard`.

        Spelled only once the admission owner takes every value staged
        (`PinnedAdmission.spellable`). A change carrying a value it refuses
        stages nothing over the capture, and is refused by `unread_refusal`.
        """
        try:
            admitted = _pinned_admission.PinnedAdmission.spellable(dict(staged))
        except (ValueError, RecursionError):
            return cls(guard=guard, staged=guard.read, derived=_NO_TRANSFORMS, spellable=False)
        return cls(
            guard=guard,
            staged=MappingProxyType({field: _models.spelled(admitted, field) for field in admitted}),
            derived=MappingProxyType(dict(derived)),
        )

    def assigned(self) -> list[str]:
        """The fields the caller staged a value for: spelled otherwise than captured, derived ones aside."""
        candidates = {*self.guard.read, *self.staged}.difference(self.derived)
        return sorted(
            field for field in candidates
            if self.guard.read.get(field) != self.staged.get(field)
        )

    def unread_refusal(self) -> tuple[_models.CommitRefusal, tuple[str, ...]] | None:
        """What refuses this change before the comment is read, and the fields it names.

        A write the caller did not declare is refused whatever the comment
        says, and so is a capture with nothing to commit over: a reading that
        would not parse or was refused admission, and an issue that pinned no comment, which the strict
        edit will not create. So is a staged state carrying a value no reading
        takes, as unsupported, whatever the comment carries.
        """
        writes = {*self.assigned(), *self.derived}
        undeclared = sorted(writes.difference(self.guard.owned))
        if undeclared:
            return _models.CommitRefusal.UNDECLARED_WRITE, tuple(undeclared)
        if not self.guard.parsed:
            return _models.CommitRefusal.MALFORMED, ()
        if not (self.guard.supported and self.spellable):
            return _models.CommitRefusal.UNSUPPORTED, ()
        if self.guard.comment_id is None:
            return _models.CommitRefusal.REPLACED, ()
        return None

    def over(self, issue: Issue, fresh: PinnedState) -> _models.CommitOutcome:
        """This change laid over `fresh` and measured, or the refusal it earns there."""
        moved = self.guard.moved(fresh.state_data)
        if moved:
            return _refused(issue, _models.CommitRefusal.PREREQUISITE_CHANGED, moved)
        derived = self._derived(fresh.state_data)
        conflicts = sorted({
            *(
                field for field in self.assigned()
                if _models.spelled(fresh.state_data, field) not in {
                    self.guard.read.get(field),
                    self.staged.get(field),
                }
            ),
            *(field for field, kept in derived.items() if kept is _models.CONFLICT),
        })
        if conflicts:
            return _refused(issue, _models.CommitRefusal.OWNED_CONFLICT, tuple(conflicts))
        return self._admitted(issue, fresh, self._candidate(fresh.state_data, derived))

    def _admitted(
        self, issue: Issue, fresh: PinnedState, candidate: dict | None,
    ) -> _models.CommitOutcome:
        """`candidate` measured whole and held to the domain's own check, or the refusal it earns."""
        if candidate is None or _pinned_admission.PinnedAdmission.payload_refusal(candidate) is not None:
            return _refused(issue, _models.CommitRefusal.UNSUPPORTED)
        length = len(_pinned_wire_format.pinned_state_body(candidate))
        if length > _pinned_wire_format.MAX_PINNED_BODY:
            return _refused(issue, _models.CommitRefusal.OVERFLOW, length=length)
        # Asked of a copy of this very candidate (`pinned_commit_models.Admits`).
        refused = None if self.guard.admits is None else self.guard.admits(
            PinnedState(state_data=json.loads(json.dumps(candidate))),
        )
        if refused is not None:
            return _refused(issue, _models.CommitRefusal.INADMISSIBLE, inadmissible=refused)
        return _models.CommitOutcome(
            _models.CommitStatus.PREPARED,
            reading=PinnedState(comment_id=fresh.comment_id, state_data=candidate),
        )

    def _candidate(self, fresh: dict, derived: dict) -> dict | None:
        """`fresh` with this change laid over it, as a reader would parse it back.

        None where a transformation made its field a value no reading takes,
        which is never spelled, as a staged one is not.
        """
        try:
            _pinned_admission.PinnedAdmission.spellable(list(derived.values()))
        except (ValueError, RecursionError):
            return None
        spellings = {field: _models.spelled(fresh, field) for field in fresh}
        spellings.update({
            field: self.staged.get(field) for field in self.assigned()
        })
        spellings.update({
            field: _models.spelling(kept) for field, kept in derived.items()
        })
        return {
            field: json.loads(spelling)
            for field, spelling in spellings.items()
            if spelling is not None
        }

    def _derived(self, fresh: dict) -> dict:
        """What each of the domain's transformations makes of its field, over the fresh value."""
        return {
            field: transform(
                _models.loaded(_models.spelled(fresh, field)),
                _models.loaded(self.guard.read.get(field)),
                _models.loaded(self.staged.get(field)),
            )
            for field, transform in self.derived.items()
        }

def _fresh(
    gh: GitHubClient, issue: Issue, change: _Change,
) -> PinnedState | _models.CommitOutcome:
    """The pinned comment read afresh as the one `change` was captured from, or the refusal that ends it first."""
    unread = change.unread_refusal()
    if unread is not None:
        return _refused(issue, *unread)
    try:
        fresh = gh.read_pinned_state(issue)
    except Exception:
        log.exception(
            "issue=#%d could not read its pinned comment to commit over it", issue.number,
        )
        return _refused(issue, _models.CommitRefusal.UNREADABLE)
    refusal: _models.CommitRefusal | None = None
    if not fresh.parsed:
        refusal = _models.CommitRefusal.MALFORMED
    elif not fresh.supported:
        refusal = _models.CommitRefusal.UNSUPPORTED
    elif fresh.comment_id != change.guard.comment_id:
        refusal = _models.CommitRefusal.REPLACED
    if refusal is not None:
        return _refused(issue, refusal)
    return fresh


def _refused(
    issue: Issue,
    refusal: _models.CommitRefusal,
    fields: tuple[str, ...] = (),
    length: int | None = None,
    inadmissible: Any = None,
) -> _models.CommitOutcome:
    """One refusal, logged; nothing was written for it."""
    log.warning(
        "issue=#%d its pinned-state commit was refused as %s (fields %s, length %s); writing nothing",
        issue.number, refusal.value, list(fields), length,
    )
    return _models.CommitOutcome(
        _models.CommitStatus.REFUSED, refusal=refusal, fields=fields, length=length,
        inadmissible=inadmissible,
    )
