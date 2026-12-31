# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Pinned conflict-replay provenance and its two-step writes.

Record the exempt input pair before the rebase destroys it, then the output
commit before publication can lose a receipt. Reads require whole commits
and the publication identity; an unfinished record names no output. What a later tick does with
the group is in `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.late_split import exemption_reading as _exemption_reading
from orchestrator.workflow.stages.conflicts import (
    models as _models,
    state as _state,
)


def _records_the_replay(
    ctx: _models._ConflictContext, replayed: _models._Replayed, pr_number,
) -> None:
    """Write what a rebase is about to replace, before it runs.

    Written only for a branch standing on the commit this issue EXEMPTS, and
    only where every end was read.

    The commit produced is blanked until `_records_the_replayed_commit` stamps it.
    """
    number = _pinned_values.as_identity(pr_number)
    if not (number and replayed.head and replayed.base_sha):
        return
    if not _exemption_reading.is_exempt(ctx.state, replayed.head):
        return
    ctx.state.set(_state._REPLAY_FROM_SHA, replayed.head)
    ctx.state.set(_state._REPLAY_FROM_BASE_SHA, replayed.base_sha)
    ctx.state.set(_state._REPLAY_PR_NUMBER, number)
    ctx.state.set(_state._REPLAY_TO_SHA, None)
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)


def _records_the_replayed_commit(
    ctx: _models._ConflictContext, replayed: _models._Replayed, rebased: str,
) -> None:
    """Stamp the commit a replay produced onto the record it completes.

    Written rather than staged: the window this record exists for is the one
    between the rebase and the permission the size gate's own grant persists.

    Silent unless the group standing here is the one this replay began, so a
    tick whose branch was never exempt spends no request -- and a record some
    other head left is not completed with a commit it has nothing to do with.
    """
    if not rebased or not _began_this_replay(ctx.state, replayed):
        return
    ctx.state.set(_state._REPLAY_TO_SHA, rebased)
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)


def _forgets_the_replay(state: PinnedState) -> None:
    """Stage the drop of a replay record that is spent; the caller writes."""
    for key in _state._REPLAY_KEYS:
        state.set(key, None)


def _began_this_replay(state: PinnedState, replayed: _models._Replayed) -> bool:
    """Whether the group standing here names the head and the fork point this replay began from."""
    recorded = _read_replay(state)
    return (
        recorded is not None
        and recorded.from_sha == replayed.head
        and recorded.from_base_sha == replayed.base_sha
    )


def _read_replay(state: PinnedState) -> _models._RecordedReplay | None:
    """The replay record on this comment, or None where there is none to read.

    The pair the replay came FROM and the pull request it was made against are
    what make a record readable at all -- without them there is nothing a
    reader could be about, and a number that cannot name a publication scopes
    no evidence to one. The commit it went TO comes back empty until a whole
    commit id is stamped.
    """
    from_sha = state.get(_state._REPLAY_FROM_SHA)
    from_base_sha = state.get(_state._REPLAY_FROM_BASE_SHA)
    number = _pinned_values.as_identity(state.get(_state._REPLAY_PR_NUMBER))
    if not (number and _commit(from_sha) and _commit(from_base_sha)):
        return None
    to_sha = state.get(_state._REPLAY_TO_SHA)
    return _models._RecordedReplay(
        from_sha=from_sha,
        from_base_sha=from_base_sha,
        to_sha=to_sha if _commit(to_sha) else "",
        pr_number=number,
    )


def _commit(recorded) -> bool:
    """Whether one recorded end is a whole object id and not an abbreviation."""
    return _formats.is_hex_of(recorded, _formats.COMMIT_LENGTHS)
