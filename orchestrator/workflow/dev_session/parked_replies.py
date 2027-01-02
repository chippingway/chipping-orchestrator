# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which fresh replies on a parked thread are a human's answer to the park.

Several roads read a parked `implementing` thread in one tick, one after the
other. Each asks a question of the fresh replies and hands the tick on by the
answer, so the answer has to come off ONE list: a reply counted on one side of a
hand-off and missing on the other is a tick each road leaves to the next, on
every poll, with nothing retried, refused, or said. That list is
`prompt_delivery`'s classification less a bare `/orchestrator add-agent-runs`
(`_answering`). The authorization park puts the id ledger alone in place of the
classification, so a pasted marker still demotes the command under it, and takes
the second cut all the same.

Which roads read this cut is in `docs/state-machine.md#_handle_in_review-label-in_review` ("Recovery
follow-up"). How a grant can leave a bare `/orchestrator add-agent-runs` unread, and why the roads leave one
out, is in `docs/state-machine.md#pinned-state` ("The one command that lifts it").
"""
from __future__ import annotations

from collections.abc import Iterable

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    prompt_delivery as _prompt_delivery,
    run_grant_request as _run_grant_request,
)


def _answering(read: Iterable) -> list:
    """The comments of one read that are not a bare `/orchestrator add-agent-runs`.

    Order is kept, since the authorization park's reading takes the last.

    Only the bare command comes out: words written beside it are guidance a
    developer is owed.
    """
    return [
        seen for seen in read
        if not _run_grant_request._is_bare_command(seen)
    ]


def _fresh_replies(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> list:
    """The replies past the park's watermark a resume would deliver.

    The pinned comment is left out by its identity (`comments_after`).
    """
    return _answering(_prompt_delivery.human_replies(
        gh.comments_after(
            issue, state.get(_pinned_keys.LAST_ACTION_COMMENT_ID),
            state_comment_id=state.comment_id,
        ),
        frozenset(_comments._orchestrator_ids(state)),
        state_comment_id=state.comment_id,
    ))
