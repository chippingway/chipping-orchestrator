# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The guarded commits a tick's staged writes land through: a developer report's, and those other owners declare.

`ReportWrite` declares what one write owns and the records it was decided on;
`ReportCommit` lands it over a fresh reading of the comment (`pinned_commit`).

The reading it is guarded by is the one the tick last synced with the comment
(`PinnedState.synced`), not the state the tick holds now, so a field the tick
changed since that reading is one the write owns: another road moving it
elsewhere refuses the write, unless both moves are kept (`ReportCommit._kept`).
What lands is laid over the tick's state, so every write behind it starts from
the comment as that commit left it. When a write that did not land withholds that
state is `ReportCommit.withholds`'s to say.

Why each write lands this way, and which moves of another road's it keeps, is
in `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import partial
from typing import Any

from github.Issue import Issue

from orchestrator.github import GitHubClient, PinnedState
from orchestrator.github.pinned_state import last_synced
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    pinned_adoption as _adoption,
    pinned_commit as _commit,
    pinned_commit_models as _models,
    report_records as _records,
)
from orchestrator.workflow.stages.implementing import state as _implementing_state
from orchestrator.workflow.stages.validating import state as _validating_state

# The report records a write is decided on unless it names others: a revision is minted past
# all three, a superseded one's bookkeeping is carried from it, and a binding
# drops one of them in the write that records another.
REPORT_RECORDS = frozenset((
    _records.DELIVERED_REPORT, _records.PENDING_REPORT, _records.CURRENT_REPORT,
))


# The refusals the candidate earns by its length or by the write's own check of
# it, which say nothing about whether the comment moved.
_ROOM = frozenset((_models.CommitRefusal.OVERFLOW, _models.CommitRefusal.INADMISSIBLE))


@dataclass(frozen=True)
class ReportWrite:
    """What one write declares about itself.

    `owned` is every field it changes, besides those the tick changed;
    `decided_on` is the records its decision was taken over, which have to read
    exactly as the tick read them; `admits` is the check the candidate laid over
    the fresh comment has to pass, where the write has one.
    """

    owned: frozenset[str]
    decided_on: frozenset[str] = REPORT_RECORDS
    admits: _models.Admits | None = None

    def admitting(self, admits: _models.Admits) -> ReportWrite:
        """The same write, its candidate held to `admits`."""
        return replace(self, admits=admits)

    def owning(self, *fields: str) -> ReportWrite:
        """The same write, owning `fields` as well."""
        return replace(self, owned=self.owned.union(fields))

    def deciding_on(self, *fields: str) -> ReportWrite:
        """The same write, decided as well on `fields`, which have to read exactly as the tick read them."""
        return replace(self, decided_on=self.decided_on.union(fields))

    def behind(self, handed: _records.HandedRun) -> ReportWrite:
        """The same write, owning what the road `handed` names retires with it, and decided on what it is decided on."""
        return self.owning(*dict(handed.retires)).deciding_on(*handed.decided_on)

    def on_the_publication(self) -> ReportWrite:
        """The same write, decided as well on the pinned fields a publication is resolved from.

        The pull request and branch the issue records, and the code-publication
        receipt -- the implementing stage's own fields.
        """
        publication = {
            _pinned_keys.PR_NUMBER, _pinned_keys.BRANCH,
            _implementing_state._PUBLISHED_SHA, _implementing_state._PUBLISHED_PR,
            _implementing_state._PUBLISHED_LEASE,
        }
        return replace(self, decided_on=self.decided_on | publication)


@dataclass(frozen=True)
class ReportCommit:
    """One issue, the state its tick holds, and the commits that land a write over its comment."""

    gh: GitHubClient
    issue: Issue
    state: PinnedState

    def staging(self) -> PinnedState:
        """A copy of the tick's state for one write to be staged on, the tick's own left as it is."""
        return self.state.copied()

    def prepares(
        self, staged: PinnedState, write: ReportWrite, *, notice: bool = False, ledger_entry: bool = False,
    ) -> _models.CommitOutcome:
        """`staged` laid over the fresh comment and measured, written nowhere.

        `write.admits`, where the write has one, is asked only of a candidate
        this build admits and one comment holds, and a refusal is
        put to `withholds`.

        `notice` is a write behind a comment on the issue thread, such as a
        park's: posting it enters the comment in the ledger of this
        orchestrator's comments and may move the issue-thread watermark, so
        both are reserved at the widest a comment id is recorded at. The
        ledger's entry is reserved over the ledger the candidate carries -- the
        fresh comment's, with the tick's own entries merged in -- for the reason
        `comments._reserve_comment_slot` gives.

        `ledger_entry` is a write behind a comment that enters the ledger and
        moves no watermark -- a notice on the pull request rather than the
        issue thread -- so only that entry is reserved, over the merged ledger
        alike.
        """
        reserved = staged.copied()
        if notice:
            reserved.set(_pinned_keys.LAST_ACTION_COMMENT_ID, _pinned_values.MAX_RECORDED_NUMBER)
        guard, kept = self._guarded(reserved, write, notice=notice or ledger_entry)
        prepared = _commit.prepare(self.gh, self.issue, guard, reserved.state_data, kept)
        self.withholds(prepared)
        return prepared

    def lands(self, staged: PinnedState, write: ReportWrite) -> Any:
        """Land `staged` over the fresh comment: the commit's outcome, or the refusal `write.admits` gave.

        Only what landed is laid over the tick's state; any other outcome is
        put to `withholds`.
        """
        guard, kept = self._guarded(staged, write)
        landed = _commit.commit(self.gh, self.issue, guard, staged.state_data, kept)
        if landed.status is _models.CommitStatus.COMMITTED:
            _adoption.adopts(self.state, landed.reading)
            self.state.withheld = False
        self.withholds(landed)
        if landed.refusal is _models.CommitRefusal.INADMISSIBLE:
            return landed.inadmissible
        return landed

    def withholds(self, outcome: _models.CommitOutcome | None = None) -> bool:
        """Keep the tick's state out of every whole-state write wherever the comment may have moved; whether it is.

        A write refused for anything outside `_ROOM`, and an edit sent and never
        confirmed, withhold it. After a refusal in `_ROOM` -- the candidate's
        length, or the write's own check of it -- the comment is read again,
        unless the state is already withheld: one
        that is still the one the tick synced with leaves the tick's state to be
        written over it. One that moved, or will not read,
        is withheld like any other.

        With no outcome -- a road whose own requests were long enough for
        somebody to edit the comment -- it is asked as a refusal in `_ROOM` is. A
        state already withheld stays so until `lands` commits a write.
        """
        if outcome is not None and outcome.status not in {
            _models.CommitStatus.REFUSED, _models.CommitStatus.UNCONFIRMED,
        }:
            return self.state.withheld
        if not self.state.withheld and (outcome is None or outcome.refusal in _ROOM):
            synced = last_synced(self.state)
            reading = self.state.copied(state_data=synced)
            fresh = _commit.reread(self.gh, self.issue, _models.PinnedCommit.capture(reading))
            if isinstance(fresh, PinnedState) and fresh.reads_as(synced):
                return False
        self.state.withheld = True
        return True

    def _guarded(
        self, staged: PinnedState, write: ReportWrite, *, notice: bool = False,
    ) -> tuple[_models.PinnedCommit, dict[str, _models.Transform]]:
        """The guard `staged` is committed under, and the fields whose two moves it keeps.

        A state nothing was read into stands for its own reading, so on it
        the tick has staged nothing of its own. `notice` is the preparation of
        a write behind a notice, which reserves the ledger entry posting it adds.
        """
        synced = last_synced(self.state)
        kept = self._kept(self._moved(synced, staged.state_data), notice=notice)
        ticked = self._moved(synced, self.state.state_data)
        guard = _models.PinnedCommit.capture(
            self.state.copied(state_data=synced),
            prerequisites=write.decided_on,
            owned={*write.owned, *ticked, *kept},
            admits=write.admits,
        )
        return guard, kept

    def _kept(self, moved: set[str], *, notice: bool = False) -> dict[str, _models.Transform]:
        """The transformation keeping both moves of each field in `moved` that has one.

        A notice's preparation derives the ledger whether or not the tick moved
        it, since the entry it reserves is laid over the fresh ledger.
        """
        both = _validating_state._BOTH_MOVES
        kept: dict[str, _models.Transform] = {
            field: partial(_both_moves, field) for field in moved if field in both
        }
        if notice or _comments._ORCH_COMMENT_IDS in moved:
            kept[_comments._ORCH_COMMENT_IDS] = partial(_merged_ledger, reserving=notice)
        return kept

    def _moved(
        self, before: dict[str, Any], after: dict[str, Any],
    ) -> set[str]:
        """Every field `after` spells otherwise than `before`, one that either lacks included."""
        fields = before.keys() | after.keys()
        return {
            field for field in fields
            if _models.spelled(before, field) != _models.spelled(after, field)
        }


def _both_moves(field: str, fresh: Any, read: Any, staged: Any) -> Any:
    """One field this write moved, beside where another road moved it, as the validating stage keeps both.

    Where that rule cannot join the two -- a value spelled as no writer of the
    field spells it -- the field is decided as any field one road alone owns
    is (`_unkept`).
    """
    kept = PinnedState(state_data=_present(field, staged))
    joined = _validating_state._keeps_both_moves(
        kept, field, _present(field, fresh), _present(field, read),
    )
    if not joined:
        return _unkept(fresh, read, staged)
    return kept.state_data.get(field, _models.ABSENT)


def _unkept(fresh: Any, read: Any, staged: Any) -> Any:
    """A move no rule joins with another road's: the write's own, unless another road moved the field elsewhere.

    The write's value stands where the fresh reading still spells the field
    as it was captured, or already as the write staged it; anything else is
    another road's move the write would otherwise put its own value back over,
    and is a conflict the commit refuses.
    """
    standing = {_models.spelling(read), _models.spelling(staged)}
    if _models.spelling(fresh) in standing:
        return staged
    return _models.CONFLICT


def _merged_ledger(fresh: Any, read: Any, staged: Any, *, reserving: bool = False) -> Any:
    """The ledger of this orchestrator's comments: the fresh one, with what this write added merged into it.

    Merged through the ledger's own writer
    (`comments._track_orchestrator_comment`), which says what a merge keeps. An
    entry that is no whole number is dropped, on either side.
    A fresh reading that is no ledger at all joins nothing, and is decided as
    a field one road alone owns is (`_unkept`).

    `reserving` is a notice's preparation: the entry posting it will add is
    reserved on the merged ledger, at the widest a comment id is recorded at,
    under an id that ledger does not already hold (`_reserve_comment_slot`).
    """
    if fresh is not _models.ABSENT and not isinstance(fresh, list):
        ledger = _unkept(fresh, read, staged)
    else:
        known = set(_whole(read))
        merged = PinnedState(state_data={_comments._ORCH_COMMENT_IDS: _whole(fresh)})
        _comments._track_orchestrator_comment(merged, *(
            entry for entry in _whole(staged) if entry not in known
        ))
        ledger = merged.get(_comments._ORCH_COMMENT_IDS)
    if not reserving or ledger is _models.CONFLICT:
        return ledger
    reserved = PinnedState(state_data=_present(_comments._ORCH_COMMENT_IDS, ledger))
    _comments._reserve_comment_slot(reserved, _pinned_values.MAX_RECORDED_NUMBER)
    return reserved.get(_comments._ORCH_COMMENT_IDS)


def _present(field: str, field_value: Any) -> dict:
    """A record carrying `field` as `field_value`, or carrying nothing for ABSENT."""
    if field_value is _models.ABSENT:
        return {}
    return {field: field_value}


def _whole(ledger: Any) -> list[int]:
    """The whole-number entries of one ledger reading, in its order."""
    if not isinstance(ledger, list):
        return []
    return [entry for entry in ledger if _pinned_values.whole_number(entry)]
