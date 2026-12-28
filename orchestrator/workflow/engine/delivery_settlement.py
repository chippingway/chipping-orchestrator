# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a delivered prompt moves: the watermarks derived from its record, and their write into pinned state.

`consumed_pairs` derives the forward updates one delivery record earns, for a
durable report or checkpoint to freeze; `settle` writes the same pairs
straight into pinned state, idempotently. Both read the record
(`delivery_records`) and nothing else about the prompt, so a change to how a
watermark advances is made here alone.

The issue thread is settled twice over, because two different questions are
asked of it. `last_action_comment_id` is the reply boundary a park waits
above, and a park, a pickup, or a grant moves it with nothing delivered.
`delivered_through_comment_id` is delivery alone. A settlement moves it from
its own value, stopping below the first omission above it, and only where it
already reaches the boundary the settled read began at, since nothing below
that boundary is in the read. The other roads that move it -- a prompt
recording the stretch it quoted, a boundary move carrying it over replies a
prompt quoted whole, a bounded park walk over our own posts -- belong to
`thread_delivery`, the owner the PR-feedback readers ask what was handed to a
developer. A record carrying no such cursor gets none from a settlement,
which cannot say where its stretch begins.

Forward updates are conservative: they never copy a live thread tip,
combine unrelated namespaces, or take an unrestricted maximum across surfaces.
A filtered entry is neither delivered nor blocking, so nothing the
classification refused authorizes advancement. Independent watermarks are
derived across surfaces without collapsing mixed snapshots. An unseen PR
comment the classification admitted is an omission, so it bounds the PR
conversation cursor without holding back the issue action watermark; one it
refused is filtered and bounds nothing. Starting watermarks are incorporated
so context omitted below them does not hold a cursor back. A snapshot taken
in two reads of the shared IssueComment id space can name `known_through`,
the newest id those reads prove complete beneath, and the PR-side cursor is
never settled past it: a comment landing on the surface read second, after
the first read, may sit below an id the record delivered on the other one.
"""
from __future__ import annotations

from collections.abc import Iterable
from types import MappingProxyType

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import delivery_fields as _fields
from orchestrator.workflow.engine.delivery_records import DeliveredInput, PromptDeliverySnapshot

_SURFACE_CURSORS = MappingProxyType({
    _fields.SURFACE_ISSUE_THREAD: _pinned_keys.LAST_ACTION_COMMENT_ID,
    _fields.SURFACE_PR_CONVERSATION: _pinned_keys.PR_LAST_COMMENT_ID,
    _fields.SURFACE_INLINE_REVIEW: _fields.PINNED_PR_LAST_REVIEW_COMMENT_ID,
    _fields.SURFACE_REVIEW_SUMMARY: _fields.PINNED_PR_LAST_REVIEW_SUMMARY_ID,
})

_Pairs = tuple[tuple[str, int | str], ...]


def consumed_pairs(
    snapshot: PromptDeliverySnapshot,
    state: PinnedState | None = None,
) -> _Pairs:
    """Derive forward updates for the pinned fields `snapshot` consumed.

    The snapshot's own starting cursors come first; a watermark it froze none
    of is read from `state` where one is given.
    """
    cursors = dict(snapshot.initial_cursors)
    if state is not None:
        for fname in _fields.WATERMARK_FIELDS:
            raw_cursor = state.get(fname)
            if fname not in cursors and isinstance(raw_cursor, int):
                cursors[fname] = raw_cursor

    pairs: list[tuple[str, int | str]] = []
    _add_review_pairs(snapshot, cursors, pairs)
    _add_action_pair(snapshot, cursors, pairs)
    _add_pr_pair(snapshot, cursors, pairs)
    if snapshot.requirements_revision:
        pairs.append(
            (_pinned_keys.USER_CONTENT_HASH, snapshot.requirements_revision),
        )
    return tuple(pairs)


def settle(
    snapshot: PromptDeliverySnapshot,
    state: PinnedState,
) -> _Pairs:
    """Directly and idempotently apply `snapshot`'s forward updates into `state`.

    A watermark already at or past its pair is left where it stands.
    """
    pairs = consumed_pairs(snapshot, state)
    for pair in pairs:
        prior = state.get(pair[0])
        if (
            isinstance(pair[1], int)
            and isinstance(prior, int)
            and prior >= pair[1]
        ):
            continue
        state.set(pair[0], pair[1])
    return pairs


def _watermark(
    delivered_entries: Iterable[DeliveredInput],
    omitted_entries: Iterable[DeliveredInput],
    initial_cursor: int | None = None,
    cursors: dict[str, int] | None = None,
) -> int | None:
    delivered_ids = [
        entry.id for entry in delivered_entries
        if entry.is_delivered
        and entry.filter_reason != _fields.REASON_ORCHESTRATOR_COMMENT
    ]
    if not delivered_ids:
        return None
    blocking_ids = [
        entry.id for entry in omitted_entries
        if _is_blocking(entry, cursors, initial_cursor)
    ]
    limit = min(blocking_ids) if blocking_ids else None
    eligible = [
        cid for cid in delivered_ids
        if (limit is None or cid < limit)
        and (initial_cursor is None or cid > initial_cursor)
    ]
    return max(eligible) if eligible else None


def _is_blocking(
    entry: DeliveredInput,
    cursors: dict[str, int] | None = None,
    fallback_cursor: int | None = None,
) -> bool:
    if not (entry.is_omitted or entry.is_partially_omitted):
        return False
    if cursors is None:
        cursor = fallback_cursor
    else:
        cursor_field = _SURFACE_CURSORS.get(entry.surface)
        cursor = cursors.get(cursor_field) if cursor_field else None
    return cursor is None or entry.id > cursor


def _add_review_pairs(
    snapshot: PromptDeliverySnapshot,
    cursors: dict[str, int],
    pairs: list[tuple[str, int | str]],
) -> None:
    inline_entries = snapshot.surface_provenance(_fields.SURFACE_INLINE_REVIEW)
    if inline_entries:
        wm_inline = _watermark(
            inline_entries, inline_entries,
            cursors.get(_fields.PINNED_PR_LAST_REVIEW_COMMENT_ID),
            cursors,
        )
        if wm_inline is not None:
            pairs.append((_fields.PINNED_PR_LAST_REVIEW_COMMENT_ID, wm_inline))

    summary_entries = snapshot.surface_provenance(_fields.SURFACE_REVIEW_SUMMARY)
    if summary_entries:
        wm_summary = _watermark(
            summary_entries, summary_entries,
            cursors.get(_fields.PINNED_PR_LAST_REVIEW_SUMMARY_ID),
            cursors,
        )
        if wm_summary is not None:
            pairs.append((_fields.PINNED_PR_LAST_REVIEW_SUMMARY_ID, wm_summary))


def _add_action_pair(
    snapshot: PromptDeliverySnapshot,
    cursors: dict[str, int],
    pairs: list[tuple[str, int | str]],
) -> None:
    thread_entries = snapshot.surface_provenance(_fields.SURFACE_ISSUE_THREAD)
    if thread_entries:
        wm_action = _watermark(
            thread_entries, thread_entries,
            cursors.get(_pinned_keys.LAST_ACTION_COMMENT_ID),
            cursors,
        )
        if wm_action is not None:
            pairs.append((_pinned_keys.LAST_ACTION_COMMENT_ID, wm_action))
        # Delivery is read from its own cursor, an omission above it
        # blocking it, and only where that cursor already reaches the
        # boundary the read began at: beneath the boundary lie comments a
        # park's stamp or a handoff crossed with nobody handed them, which
        # this read never saw, and a stretch carried over them would count
        # them delivered.
        through = cursors.get(_fields.PINNED_DELIVERED_THROUGH)
        if through is None or through < cursors.get(_pinned_keys.LAST_ACTION_COMMENT_ID, through):
            return
        wm_delivered = _watermark(
            thread_entries, thread_entries, through,
            {**cursors, _pinned_keys.LAST_ACTION_COMMENT_ID: through},
        )
        if wm_delivered is not None:
            pairs.append((_fields.PINNED_DELIVERED_THROUGH, wm_delivered))


def _add_pr_pair(
    snapshot: PromptDeliverySnapshot,
    cursors: dict[str, int],
    pairs: list[tuple[str, int | str]],
) -> None:
    pr_entries = snapshot.surface_provenance(_fields.SURFACE_PR_CONVERSATION)
    target = snapshot.issue_watermark_field
    if pr_entries or target == _pinned_keys.PR_LAST_COMMENT_ID:
        # Nothing past what the reads prove complete: the shared cursor
        # stepping over an id there would step over whatever landed on
        # the other surface between the two reads.
        issue_space = tuple(
            entry for entry in snapshot.entries
            if entry.surface in (
                _fields.SURFACE_ISSUE_THREAD, _fields.SURFACE_PR_CONVERSATION,
            )
            and (snapshot.known_through is None or entry.id <= snapshot.known_through)
        )
        wm_pr = _watermark(
            issue_space, issue_space,
            cursors.get(_pinned_keys.PR_LAST_COMMENT_ID),
            cursors,
        )
        if wm_pr is not None:
            pairs.append((_pinned_keys.PR_LAST_COMMENT_ID, wm_pr))
