# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a manifest correction's launch and its answer are held to beyond the pinned comment.

The comment says whether the attempt still stands (`correction_standing`);
this says whether the issue still does, read afresh off GitHub rather than off
the snapshot the dispatch began on.

STANDS licenses the step. HELD is a `paused` or `backlog` hold. MOVED is proof the
requirements or the saved context changed, and DISOWNED that the issue was closed
or is off `workflow:decomposing`. UNREAD is a reading GitHub would not answer, or a
comment the attempt is not proved to stand on, which licenses nothing.

Which steps ask, and what each answer does to the attempt, is in
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing`.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from enum import StrEnum

from github.Issue import Issue

from orchestrator.github import GitHubClient, PinnedState
from orchestrator.github.issues import issue_is_closed
from orchestrator.github.labels import hard_skip_control_label
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    content_hash as _content_hash,
    record_admission as _record_admission,
)
from orchestrator.workflow.stages.decomposition import (
    correction_commits as _commits,
    correction_records as _records,
    correction_standing as _standing,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# What a reading of the attempt says where it is no longer the tick's to answer
# for: another record's or cycle's, a claim nobody can read, or none at all.
_NOT_ITS_OWN = frozenset((_standing.Standing.DISPLACED, _standing.Standing.DAMAGED, _standing.Standing.ABSENT))


class Live(StrEnum):
    """What the issue, read afresh, says of a correction's launch or of acting on its answer."""

    STANDS = "stands"
    HELD = "held"
    MOVED = "moved"
    DISOWNED = "disowned"
    UNREAD = "unread"


def controls(gh: GitHubClient, issue: Issue) -> tuple[Live, Issue | None]:
    """What `issue`, fetched now, says of its controls and its owner, beside the issue fetched where it stands."""
    try:
        fresh = gh.get_issue(issue.number)
    except Exception:
        log.exception("issue=#%d could not be read for its manifest correction; holding it", issue.number)
        return Live.UNREAD, None
    if hard_skip_control_label(fresh) is not None:
        return Live.HELD, None
    if issue_is_closed(fresh) or gh.workflow_label(fresh) != WorkflowLabel.DECOMPOSING:
        return Live.DISOWNED, None
    return Live.STANDS, fresh


def reads(gh: GitHubClient, issue: Issue, state: PinnedState, source: _records.CorrectionSource) -> Live:
    """What `issue`, fetched now with its thread, says of the correction `source`'s rejected answer earned.

    `state` is the caller's record, whose ledger of our own posts is what keeps
    them out of the fingerprint, as the drift check keeps them out. The issue
    is fetched again behind the thread's read, and judged by that last fetch.
    """
    first = controls(gh, issue)[0]
    if first is not Live.STANDS:
        return first
    try:
        thread = list(gh.comments_after(issue, None, state_comment_id=state.comment_id))
    except Exception:
        log.exception("issue=#%d its thread could not be read for its manifest correction; holding it", issue.number)
        return Live.UNREAD
    live, fresh = controls(gh, issue)
    if live is not Live.STANDS:
        return live
    return Live.STANDS if source.requirements in _revisions(fresh, state, thread) else Live.MOVED


def _revisions(fresh: Issue, state: PinnedState, thread: list) -> frozenset[str]:
    """The requirements `fresh` reads as over its whole `thread`, and over the stretch through `state`'s boundary.

    The stretch only where a boundary stands; with none, the whole thread alone.
    """
    ours = _comments._orchestrator_ids(state)
    whole = _content_hash._compute_user_content_hash(fresh, ours, comments=thread)
    floor = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    if not isinstance(floor, int):
        return frozenset((whole,))
    read = [seen for seen in thread if seen.id <= floor]
    return frozenset((whole, _content_hash._compute_user_content_hash(fresh, ours, comments=read)))


def answers(gh: GitHubClient, issue: Issue, state: PinnedState, source: _records.CorrectionSource) -> Live:
    """What the pinned comment and then the issue, read afresh, say of making anything of `source`'s correction.

    The comment first, read as the tick's own (`CorrectionCommit.fresh`): one
    another road or a human wrote since the tick last synced with it, or nobody
    could read, withholds the tick's state and is UNREAD. UNREAD too is one that no
    longer carries `source`'s attempt bound to its record and cycle, or that proves
    its saved context neither standing nor moved (`correction_standing.moved`); one
    that proves it moved is MOVED. Then the issue (`reads`); and then, where that
    stands, the comment once more behind those requests (`record_admission.stands`),
    a move met there being UNREAD.
    """
    reading = _commits.CorrectionCommit(gh, issue, state).fresh()
    if isinstance(reading, _commits.CorrectionOutcome) or state.withheld:
        log.info("issue=#%d its pinned comment no longer reads as its manifest correction's tick read it", issue.number)
        return Live.UNREAD
    held = _standing.read(reading, issue.number)
    own = held.attempt is not None and held.attempt.source == source
    if not own or held.standing in _NOT_ITS_OWN:
        return Live.UNREAD
    moved = _standing.moved(reading, source)
    if moved is _standing.Standing.STALE:
        return Live.MOVED
    if moved is not None:
        return Live.UNREAD
    live = reads(gh, issue, state, source)
    if live is Live.STANDS and not _record_admission.stands(gh, issue, state):
        live = Live.UNREAD
    return live


# The circuit's judge of one pinned reading, and the caller's question of the issue beyond it.
_Judge = Callable[[PinnedState], bool]
_Question = Callable[[], bool]


def uncontrolled(judged: _Judge, still: _Question, reading: PinnedState) -> bool:
    """Whether `judged` grants the launch on `reading` and the issue, read afresh behind it, `still` stands."""
    return judged(reading) and still()


def resolves(gh: GitHubClient, issue: Issue, state: PinnedState, source: _records.CorrectionSource) -> bool:
    """Whether the issue still stands for the correction's next write (`reads`), said where not."""
    live = reads(gh, issue, state, source)
    if live is Live.STANDS:
        return True
    log.info("issue=#%d reads %s ahead of its manifest correction's next write; holding it", issue.number, live.value)
    return False
