# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read and write the exact commit, lease, and pull-request publication receipt.

The issue pointer and published PR remain distinct. A receipt answers a
recovery only when its lease and publication match the attempt, and its
three recorded fields are written together. What each field answers is on
`docs/state-machine.md#pinned-state` ("Late generation state").
"""
from __future__ import annotations

from orchestrator.github import pinned_state as _pinned_state
from orchestrator.typed_values import (
    pinned_formats as _formats,
    pinned_keys as _pinned_keys,
    pinned_values as _pinned_values,
)
from orchestrator.workflow.stages.implementing import (
    state as _state,
)


def _published_commit(state: _pinned_state.PinnedState) -> str:
    """The commit this stage last pushed, or "" where none was.

    Read fail-closed like every other late commit field, so a hand-edited
    value is no publication rather than an unmeasured one.
    """
    return _formats.as_hex(
        state.get(_state._PUBLISHED_SHA), _formats.COMMIT_LENGTHS,
    ) or ""


def _published_lease(state: _pinned_state.PinnedState) -> str:
    """The head the recorded publication replaced, or "" where none is named.

    Read fail-closed like every other late commit field, and empty is a
    receipt that vouches for no moved head at all -- an initial publication,
    which froze no head, or one written before this pair was recorded.
    """
    return _formats.as_hex(
        state.get(_state._PUBLISHED_LEASE), _formats.COMMIT_LENGTHS,
    ) or ""


def _recorded_pull_request(state: _pinned_state.PinnedState) -> int:
    """The pull request this ISSUE records, or 0 where none is readable.

    The publication a stage is working on, as against the one a receipt is
    about: the two agree on every ordinary tick and the receipt's own is what
    a landed push is proved by.

    Read fail-closed like every other late identity.
    """
    return _pinned_values.as_identity(state.get(_pinned_keys.PR_NUMBER)) or 0


def _published_pull_request(state: _pinned_state.PinnedState) -> int:
    """The pull request the recorded publication went onto, or 0 for none.

    The third member of the receipt group, and the one the bookkeeping behind
    a landed push is bound by: the commit says what reached a remote, the head
    it replaced dates that to one attempt, and this says which pull request
    now carries it.

    Read fail-closed like every other late identity, so a hand-edited or
    truncated value is no pull request rather than one nothing checked.
    """
    return _pinned_values.as_identity(state.get(_state._PUBLISHED_PR)) or 0


def _claims_a_value(state: _pinned_state.PinnedState, key: str) -> bool:
    """Whether the record CARRIES something at `key` rather than an absence.

    `None` and `""` are the only two values read as an absence, and they are
    named rather than tested for falsehood. The payload is JSON, so a field
    can hold anything a hand edit or a half-written crash leaves -- `false`,
    `0`, `[]`, `{}` -- and every one of those is falsy in Python while being
    exactly the damage the reader below exists to catch. Written as "empty
    means absent" that refusal is bypassed by the shapes nobody wrote on
    purpose, which is the one set it most has to answer for.
    """
    if not state.carries(key):
        return False
    written = state.get(key)
    return written is not None and written != ""


def _publication_from(
    state: _pinned_state.PinnedState, head: str, pull_request: int,
) -> str:
    """The commit recorded as pushed FROM this head onto this pull request.

    All three date one push to one attempt, and the caller supplies both of
    the facts it is proving against: the head it froze, and the pull request
    it froze that head on. A receipt naming another number is an earlier
    publication of this issue's, and one naming none is a record this build
    cannot tie to any publication at all -- both answer "" rather than being
    taken at their word, since what the answer licenses is a carve-out from
    the refusal that catches somebody else's branch move.

    A caller with no head of its own is claiming nothing here, and gets "".
    """
    if not head or _published_lease(state) != head:
        return ""
    if not pull_request or _published_pull_request(state) != pull_request:
        return ""
    return _published_commit(state)


def _record_publication(
    state: _pinned_state.PinnedState,
    published: str,
    superseded: str,
    pull_request: int = 0,
) -> None:
    """Record the commit a push put on the remote, and the head it replaced.

    The pull request goes down with them. All three are written on every
    receipt: a member the caller names none for is cleared, never inherited
    from the receipt before.
    """
    state.set(_state._PUBLISHED_SHA, published)
    state.set(_state._PUBLISHED_PR, pull_request or None)
    state.set(_state._PUBLISHED_LEASE, superseded or None)
