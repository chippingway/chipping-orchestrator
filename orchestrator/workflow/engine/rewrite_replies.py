# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The operator replies an auto-rebase attempt's park was answered with, and which of them are the attempt's.

What a reply to an `auto_base_rebase_*` park says is asked here: whether it
only asks for the retry, or carries a human's words.

Everything here is staged, for a write of the caller's. Which replies are the
attempt's, why a spent retry is recorded read on both marks, why the baseline
moves only where the current fingerprint reproduces it, and which write each
road spends one in are in `docs/state-machine.md#base-refresh` ("Base refresh").
"""
from __future__ import annotations

import itertools
import logging
import re
from dataclasses import dataclass, replace

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    content_hash as _content_hash,
    messages as _messages,
)

log = logging.getLogger("orchestrator.workflow")

# The two marks a spent retry is recorded read on, which a write spending one owns.
REPLY_FIELDS = (_pinned_keys.LAST_ACTION_COMMENT_ID, _pinned_keys.USER_CONTENT_HASH)

# The whole of a reply that asks for the retry its park offered and nothing
# else, its whitespace collapsed. A word beside it is no longer only a retry.
_RETRY_ONLY = re.compile(
    r"(?:please[ ,]+)?(?:re-?try|try again)(?:[ ,]+please)?[.!]*",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class AttemptReplies:
    """The bounds of the replies that answered an attempt's park: past `after`, through `through`.

    `through` None sets no upper bound, as for a park the handoff itself
    retires. Which comments inside the bounds count is `_replies`'s to say.
    """

    after: int | None
    through: int | None = None

    @classmethod
    def past(cls, state: PinnedState) -> AttemptReplies:
        """The bounds past the shared watermark `state` carries, with no lower one where none whole is recorded."""
        floor = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
        return cls(after=floor if _pinned_values.whole_number(floor) else None)


def released_by(state: PinnedState, through: int | None) -> AttemptReplies | None:
    """The bounds of the replies a road the reply `through` released was answered with, or None where no reply did.

    Asked before that road writes anything, while `state` still carries the
    watermark those replies were written past.
    """
    return None if through is None else replace(AttemptReplies.past(state), through=through)


def records_the_retry(gh: GitHubClient, issue: Issue, state: PinnedState, replies: AttemptReplies | None) -> None:
    """Stage the retry acknowledgments among `replies` read, for the caller's own write to land.

    The leading run of them, up to the first reply that says anything more,
    on the shared watermark -- and on the requirements baseline where that
    already covers the thread up to the watermark they were written past.
    """
    if replies is None:
        return
    read = list(issue.get_comments())
    answered = _replies(gh, issue, state, replies, read=read)
    spent = list(itertools.takewhile(_acknowledges_the_retry, answered))
    if not spent:
        return
    newest = spent[-1].id
    if newest > (AttemptReplies.past(state).after or 0):
        state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, newest)
    if state.get(_pinned_keys.USER_CONTENT_HASH) == _baseline_through(issue, state, read, replies.after):
        state.set(_pinned_keys.USER_CONTENT_HASH, _baseline_through(issue, state, read, newest))
    log.info(
        "issue=#%d records %d retry acknowledgment(s) to its auto-rebase attempt as read with it",
        issue.number, len(spent),
    )


def replied_past_the_watermark(gh: GitHubClient, issue: Issue, state: PinnedState) -> bool:
    """Whether any reply (`_replies`) stands past the shared reply watermark."""
    return bool(_replies(gh, issue, state, AttemptReplies.past(state)))


def _acknowledges_the_retry(reply) -> bool:
    """Whether one reply asks for the retry and says nothing else a developer could act on."""
    if _messages._is_bare_orchestrator_continue(reply):
        return True
    written = " ".join((reply.body or "").split())
    return _RETRY_ONLY.fullmatch(written) is not None


def _replies(
    gh: GitHubClient, issue: Issue, state: PinnedState, replies: AttemptReplies, *, read: list | None = None,
) -> list:
    """The comments inside `replies`'s bounds that `content_hash._is_hidden_comment` does not hide, in thread order.

    Cut from `read` where the caller holds the thread already, and from a
    read of its own otherwise.
    """
    ours = _comments._orchestrator_ids(state)
    return [
        reply for reply in gh.comments_after(issue, replies.after, comments=read)
        if not _content_hash._is_hidden_comment(reply, ours)
        and (replies.through is None or reply.id <= replies.through)
    ]


def _baseline_through(issue: Issue, state: PinnedState, read: list, last: int | None) -> str:
    """The requirements baseline over the title, the body, and the thread `read` through comment `last`, if any."""
    through = [seen for seen in read if seen.id <= (last or 0)]
    return _content_hash._compute_user_content_hash(
        issue, _comments._orchestrator_ids(state), comments=through,
    )
