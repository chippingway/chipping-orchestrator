# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The spent-budget park an initial decomposition meets, and what lifts it.

The hold is the engine's (`retry_hold`). What is here is this stage's answers to it: the replies
that count, the session a grant retires, and the write asked to carry the grant and that
retirement. Which roads of the tick the park stands ahead of, and what one grant buys, is step 1 of
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing` ("`_handle_decomposing`").
"""
from __future__ import annotations

from functools import partial

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.comments import filter_trusted
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    park_watermarks as _park_watermarks,
    retry_budget as _retry_budget,
    retry_hold as _retry_hold,
)
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.stages.decomposition import (
    late_relabel as _late_relabel,
    session as _session,
)


def _replay_owed_notice(gh: GitHubClient, issue: Issue, state: PinnedState) -> None:
    """Say the sentence a stranded retry-cap park still owes, bounded on an initial decomposition.

    The repair of a write lost behind that notice then stops below a reply no
    run read rather than ratchet over it, wherever the delivery stood. A late
    adjudication's park is replayed unbounded, as its road delivers it.
    """
    initial = not _late_relabel._adjudication_is_live(_late_state.read_late_generation(state))
    with _park_watermarks.bounded_parks(initial):
        _retry_budget._replay_owed_notice(gh, issue, state)


def _park_owns_the_tick(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Whether a standing retry-cap park stops this tick where it is.

    The shared hold's question (`retry_hold.park_owns_the_tick`), asked with
    this stage's answers.
    """
    return _retry_hold.park_owns_the_tick(gh, issue, state, _retry_hold.RetryHold(
        role="decomposer",
        replies=partial(_trusted_replies, gh, issue, state),
        retire=partial(_retire_with_the_park, state),
        persist=partial(gh.write_pinned_state, issue, state),
    ))


def _retire_with_the_park(
    state: PinnedState, answered: list, reading: object,
) -> None:
    """Retire the decomposer session a grant takes down beside the park, in memory; its spec stays.

    The replies are not consumed here. They stay past the boundary for the fresh spawn the attempt
    buys: consumed, one a bounded park held would reach that spawn only through the excerpt a
    decompose prompt cuts its thread to, and a run a pause or a refused launch declined would leave
    it consumed unread.
    """
    _session._retire_decomposer_session(state)


def _trusted_replies(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> tuple[list, None]:
    """What trusted humans have said since this park put its question.

    Read past the reply boundary, and then past the newest comment recorded as
    ours beyond it, this park's notice where its post came back with an id: a
    bounded park's boundary stays below the replies it held, which were written
    before its question was asked. A thread nobody could read answers with none.
    """
    thread = _retry_hold.read_or_hold(issue, partial(
        gh.comments_after, issue, state.get(_pinned_keys.LAST_ACTION_COMMENT_ID),
    ))
    if thread is None:
        return [], None
    ours = _comments._orchestrator_ids(state)
    asked = max(
        (seen.id for seen in thread if seen.id in ours),
        default=0,
    )
    return filter_trusted([seen for seen in thread if seen.id > asked]), None
