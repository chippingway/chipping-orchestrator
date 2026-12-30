# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Say once what a standing park is for, and recognize the sentence after a crash.

One protocol over the `park_notice_values.ParkSpec` each park declares. The
sentence is staged as owed, in a pinned field, and that write is asked for
before a word of it is said; whether it has to be confirmed first is the
caller's to decide. The thread is the record of what was said, and none of this
grants or spends a launch. What a notice found, missing, or unreadable costs is in
`docs/state-machine.md#pinned-state` ("Pinned state" and "The retry
budget")."""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    delivery_receipts as _receipts,
    guards as _guards,
    park_notice_values as _park_notice_values,
    park_watermarks as _park_watermarks,
)

log = logging.getLogger("orchestrator.workflow")


def stands(state: PinnedState, spec: _park_notice_values.ParkSpec) -> bool:
    """Whether this issue is stopped, right now, on the park `spec` names.

    Both halves are asked. The flag alone is every stage's park, and the
    reason alone outlives a park something has already taken down.
    """
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    return state.get(_pinned_keys.PARK_REASON) == spec.reason


def reconcile(
    gh: GitHubClient, issue: Issue, state: PinnedState, spec: _park_notice_values.ParkSpec,
) -> _park_notice_values.NoticeReading:
    """Discharge an obligation the thread shows was already discharged.

    What the pinned write lost behind that post was carrying is put back: the
    sentence is marked said, and the watermark is moved by the rule the park and the
    scope this call runs in name (`_repair_watermark`), which is not always
    the one the lost delivery ran under.

    Nothing is posted and nothing is decided. A notice the thread does not
    carry is left exactly as it was, for the delivery to say, and one on a
    thread that could not be read is left so for a later reading. An obligation
    nobody holds reads as `SAID`.
    """
    message = spec.message(state)
    if message is None:
        return _park_notice_values.NoticeReading.SAID
    delivered = _delivered_id(gh, issue, state, spec, message)
    if delivered is _park_notice_values._UNREADABLE_THREAD:
        return _park_notice_values.NoticeReading.UNREADABLE
    if delivered is None:
        return _park_notice_values.NoticeReading.UNSAID
    log.info(
        "issue=#%d already carries its %s notice; recording it as said rather "
        "than saying it twice",
        issue.number, spec.label,
    )
    spec.settle(state)
    _repair_watermark(gh, issue, state, spec, delivered)
    spec.emit(gh, issue, state, spec.phases.RECONCILED)
    return _park_notice_values.NoticeReading.SAID


def deliver(
    gh: GitHubClient, issue: Issue, state: PinnedState, spec: _park_notice_values.ParkSpec,
) -> bool:
    """Say what a standing park is for, where the obligation to say it still stands.

    The thread is not read for the sentence: that is `reconcile`'s, asked
    first. Returns whether anything was said.

    The obligation is dropped between the post and the caller's write, which
    is the only order that fails the right way: where the park's own write
    landed, a crash in that window leaves the obligation persisted for a
    sentence the thread already has, which `reconcile` settles, rather than
    dropping one nobody ever said.
    """
    message = spec.message(state)
    if message is None:
        return False
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} {message}",
        reason=spec.reason,
        keep_reason=True,
        bounded=spec.bounded,
    )
    spec.settle(state)
    spec.emit(gh, issue, state, spec.phases.DELIVERED)
    return True


def replay(
    gh: GitHubClient, issue: Issue, state: PinnedState, spec: _park_notice_values.ParkSpec,
) -> bool:
    """Say what a standing park is for, if nothing ever did, and write the settled obligation.

    A thread that could not be read is left for the next tick rather than
    posted over. Returns whether the sentence was said or recognized here.

    The write is taken here rather than left to the caller, because the caller
    is a hold or a tick that may be about to return without writing anything
    at all -- which is exactly how the sentence was stranded.
    """
    if not stands(state, spec) or spec.message(state) is None:
        return False
    reading = reconcile(gh, issue, state, spec)
    if reading is _park_notice_values.NoticeReading.UNREADABLE:
        return False
    if reading is _park_notice_values.NoticeReading.UNSAID:
        deliver(gh, issue, state, spec)
    gh.write_pinned_state(issue, state)
    return True


def _repair_watermark(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    spec: _park_notice_values.ParkSpec,
    delivered: int,
) -> None:
    """Move the watermark toward a notice found on the thread whose write was lost.

    A bounded park, and any park whose repair runs inside a bounded-park scope
    (`park_watermarks.bounded_parks`), walks it: the notice enters the id
    ledger its lost write never reached, and the walk goes through our own
    identified comments and no further, so it stops below the notice wherever
    a reply nobody read sits between the mark and it. Every other repair
    ratchets the watermark to the comment that actually carried the notice.

    The scope asked is the one this repair runs in, not the one the lost
    delivery ran under: the repair can walk where the delivery had
    ratcheted, and can leave the watermark below where the lost write would
    have put it.
    """
    if spec.bounded or _park_watermarks._parks_bounded():
        said_before = _comments._orchestrator_ids(state)
        _comments._track_orchestrator_comment(state, delivered)
        _park_watermarks._stamp_read_this_far(gh, issue, state, said_before)
        return
    prior = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    if not isinstance(prior, int) or delivered > prior:
        state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, delivered)


def _delivered_id(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    spec: _park_notice_values.ParkSpec,
    message: str,
) -> int | None | object:
    """The id of this notice's own comment on the thread, if it is there.

    The whole sentence is matched rather than a marker, because this notice
    carries none of its own and the mention prefixed to it is not part of what
    was recorded. Who may have written it is `delivery_receipts.carrying`'s to
    say. The highest match is reported, so the repair works from the
    last thing said rather than the first.

    A read that could not be taken answers `_UNREADABLE_THREAD`, which is a
    different thing from finding nothing (`NoticeReading`).
    """
    # The response boundary is the floor an undelivered notice is looked for
    # above. An unbounded delivery whose post came back with an id ratchets it
    # to the notice, so a sentence whose write failed sits ABOVE the mark its
    # post should have moved. Even a completed delivery can leave its notice
    # above the mark: an unbounded post that returned no id leaves the mark
    # where it was, and a bounded delivery walks it only through our own
    # identified comments, so it stops below a reply nobody read.
    try:
        thread = gh.comments_after(issue, state.get(_pinned_keys.LAST_ACTION_COMMENT_ID))
    except Exception:
        log.exception(
            "issue=#%d could not be read for %s %s notice already posted; "
            "leaving it owed and saying nothing this tick rather than "
            "repeating a sentence the thread may already carry",
            issue.number, _article(spec.label), spec.label,
        )
        return _park_notice_values._UNREADABLE_THREAD
    said = [issue_comment.id for issue_comment in _receipts.carrying(gh, thread, message)]
    return max(said) if said else None


def _article(label: str) -> str:
    """The indefinite article a log line puts before `label`: "an agent-run-limit", "a retry-cap"."""
    return "an" if label[:1] in set("aeiou") else "a"
