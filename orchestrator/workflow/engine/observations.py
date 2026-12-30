# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Latch and settle the closes this process has observed for each issue owner.

A latch keeps the cycle it ends once a reader proved it (`scope_close`), and the
moment it was read at where its reader knew one, so a close another poller on
this host settled cannot end the cycle that poller started after it
(`close_ends`). What a latch holds back, and when its settlement waits, are in
`docs/state-machine.md#stage-handlers` ("Closed-owner cleanup sweep")."""
from __future__ import annotations

from orchestrator.workflow.engine import observation_state as _observation_state


def observe_close(
    repo_slug: str, issue_number: int, read_at: int | None = None, *, fresh: bool = False,
) -> None:
    """Latch a close this poll saw, so what reads it cannot miss it.

    `read_at` is the moment its reader gives the read that found the issue closed, where it
    knew one (`claim_notes.moment`): one no later than that read, or one taken behind a read
    made under the issue's writer claim. A latch keeps the latest moment it is given. Each is
    a closed reading, and what one proves -- that no other poller has held the issue since it
    was taken -- the newest proves soonest: a close read again after another poller restarted
    the cycle is a close of the fresh cycle, which an older moment would never
    tie to it.

    A `fresh` reading -- one just read, or latched ahead of a read that decides
    it anew, rather than an owed one handed back unchanged -- withdraws a
    settlement a publication hold postponed (`settle_close`): that drop was
    decided for the readings latched before it. At worst that costs one more
    pass over a reading that owes nothing, where the drop would have cost the
    close.
    """
    key = _observation_state._owner_key(repo_slug, issue_number)
    with _observation_state._lock:
        _observation_state._observed.add(key)
        if fresh:
            _observation_state._deferred.discard(key)
        if read_at is not None:
            moment = int(read_at)
            _observation_state._since[key] = max(moment, _observation_state._since.get(key, moment))


def scope_close(repo_slug: str, issue_number: int, cycle_id: int) -> None:
    """Say which cycle the close held on this issue ends.

    Taken only where a read of the record is followed by a read of the issue
    that still finds it closed -- and, for a contender, a read of the record
    again that still names this cycle -- or where both are taken under this
    process's writer claim: either way the issue was closed while the record
    named this cycle, so this is the cycle a close ends. A record read after a
    closed reading proves nothing of the kind -- another poller on this host
    may have settled the cycle that close ended and started a fresh one in
    between, an operator's restart being exactly that -- and only the scope
    tells a close that ended the old one from a close that ends the new one.
    """
    with _observation_state._lock:
        _observation_state._scopes[_observation_state._owner_key(repo_slug, issue_number)] = int(cycle_id)


def close_ends(
    repo_slug: str, issue_number: int, cycle_id: int, *, repo_id: int | None = None,
) -> bool:
    """Whether the close held on this issue is one that ends this cycle (`observation_state._ends`).

    Asked under the issue's writer claim, with the repository's id; what ties a
    close to this cycle is `_ends`'s to say. A close that does not end the
    cycle is still held, routing the issue to a pass under the claim.
    """
    key = _observation_state._owner_key(repo_slug, issue_number)
    with _observation_state._lock:
        return _observation_state._ends(key, cycle_id, repo_id)


def close_scope(repo_slug: str, issue_number: int) -> int | None:
    """The cycle the close held on this issue ends, or `None` if none is known.

    `None` both where no close is held and where one is held that no read has
    tied to a cycle.
    """
    key = _observation_state._owner_key(repo_slug, issue_number)
    with _observation_state._lock:
        if key not in _observation_state._observed:
            return None
        return _observation_state._scopes.get(key)


def close_observed(repo_slug: str, issue_number: int) -> bool:
    """Whether a close is latched on this issue and nothing has settled it, asked at the cost of no request."""
    with _observation_state._lock:
        return _observation_state._owner_key(repo_slug, issue_number) in _observation_state._observed


def observed_closes(repo_slug: str) -> frozenset[int]:
    """Which of this repo's issues are owed a cleanup pass regardless."""
    with _observation_state._lock:
        return frozenset(
            issue_number
            for held_slug, issue_number in _observation_state._observed
            if held_slug == repo_slug
        )


def settle_close(repo_slug: str, issue_number: int) -> None:
    """Drop a latched close, or postpone the drop while a publication hold stands on the issue.

    The receipt memo goes with it, so an observation made later against the
    same issue is not taken for receipted already, and the generation moves in the same
    breath, so a receipt still being posted as this runs leaves no memo behind
    it.

    A postponed drop is taken as the last hold goes
    (`publication_holds.release_publication`), unless a `fresh` close is
    latched before then (`observe_close`). Until then the latch keeps
    its scope but not its moment, so it ties to no cycle it was not scoped to.
    """
    key = _observation_state._owner_key(repo_slug, issue_number)
    with _observation_state._lock:
        if key in _observation_state._publishing:
            _observation_state._deferred.add(key)
            _observation_state._since.pop(key, None)
            return
        _observation_state._settled(key)
