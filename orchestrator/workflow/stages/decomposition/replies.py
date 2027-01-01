# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One read of a parked decomposition's thread, and everything its resume owes it.

A parked `decomposing` tick asks its thread three questions -- whether the
requirements moved under the park, what the locked decomposer session is
handed, and how far the issue may record the thread as answered -- and the
three have to be about one read. Read apart, a reply landing between two of
them is quoted and left unrecorded, recorded and never quoted, or measured as
an edit by the drift check while the resume beside it delivers it as an
answer. So the thread is read here, once, and every answer is cut from that
read.

Which other ticks take the read, how its replies are classified, and what a run
settles of it are in
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing`.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, replace

from github.Issue import Issue

from orchestrator.agents.models import AgentResult, is_shutdown_sweep_interrupted
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    content_hash as _content_hash,
    delivery_fields as _delivery_fields,
    delivery_settlement as _delivery_settlement,
    prompt_context as _prompt_context,
    prompt_delivery as _prompt_delivery,
    retry_ledger as _retry_ledger,
    run_grant_request as _run_grant_request,
)
from orchestrator.workflow.engine.delivery_records import PromptDeliverySnapshot
from orchestrator.workflow.stages.decomposition import (
    correction_standing as _correction_standing,
)

log = logging.getLogger("orchestrator.workflow")

# The excerpt bound the replies past the boundary do not have; what one cut
# would cost is `DecomposerReplies.conversation`'s to say.
_UNBOUNDED_EXCERPT = None

# Between the conversation a fresh spawn is quoted and the replies beside it,
# as between any two comments a prompt quotes.
_SECTION_BREAK = "\n\n"


@dataclass(frozen=True)
class DecomposerReplies:
    """One frozen read of a decomposition's thread: what a park had read, and what a run is handed.

    `read` is the thread as `comments_after` answers it and `floor` the reply
    boundary it was read under. `delivery` records what a run is handed of it
    -- a resume the replies past that boundary, a fresh decomposition what
    `conversation` lays there -- and its `rendered_text` is what that run's
    prompt quotes, so what the decomposer saw and what the issue records as
    answered are one fact rather than two readings that agree.
    """

    read: tuple
    floor: int | None
    delivery: PromptDeliverySnapshot

    @property
    def answered(self) -> tuple:
        """The comments at or below the boundary: the thread the park had already read.

        No boundary is a park that has read nothing.
        """
        if not isinstance(self.floor, int):
            return ()
        return tuple(seen for seen in self.read if seen.id <= self.floor)

    @property
    def followup(self) -> str | None:
        """The resume prompt, or None where nothing past the boundary is a reply to deliver."""
        if not self.delivery.delivered_inputs(_delivery_fields.SURFACE_ISSUE_THREAD):
            return None
        return self.delivery.rendered_text

    @property
    def pending(self) -> tuple:
        """The comments past the boundary: the thread the park has not read yet, whoever wrote them."""
        answered = {seen.id for seen in self.answered}
        return tuple(seen for seen in self.read if seen.id not in answered)

    def conversation(self, issue: Issue, state: PinnedState) -> DecomposerReplies:
        """This read as a fresh decomposition is handed it: the conversation, then the replies.

        What the park had already read is cut to the bound every decompose
        prompt quotes its thread under; what the prompt admits past the boundary is
        quoted whole. A reply cut there would hold the boundary below it, and under a
        baseline that counts it (`engine/content_hash.py` says which comments one
        does) the next reply would leave neither the whole
        thread nor the answered part matching that baseline: an edit nobody
        made, resetting the session this spawn opens.
        """
        earlier = _quoted(self.answered, state)
        replies = _quoted(self.pending, state, max_chars=_UNBOUNDED_EXCERPT)
        return replace(self, delivery=_prompt_delivery.create_prompt_delivery_snapshot(
            entries=earlier.entries + replies.entries,
            rendered_text=_SECTION_BREAK.join(text for text in (earlier.rendered_text, replies.rendered_text) if text),
            requirements_revision=_content_hash._compute_user_content_hash(
                issue, _comments._orchestrator_ids(state), comments=list(self.read),
            ),
            state=state,
        ))

    def bounds(self, issue: Issue, state: PinnedState) -> bool:
        """Whether this read's boundary is the one `state`'s requirements baseline was settled through.

        So the boundary is what a run read up to, and a park walking from it
        stops short of no comment that run read: a boundary nothing settled
        names no stretch a run was handed, and bounds nothing.
        """
        answered = _content_hash._compute_user_content_hash(
            issue, _comments._orchestrator_ids(state), comments=list(self.answered),
        )
        return answered == state.get(_pinned_keys.USER_CONTENT_HASH)

    def settle(self, state: PinnedState, agent_result: AgentResult) -> None:
        """Stage what `delivery` handed this run as answered: boundary, forward only, and baseline.

        A run `is_shutdown_sweep_interrupted` takes settles nothing. Whether it
        was invoked, accounted, and unheld is the caller's to have asked.
        """
        if not is_shutdown_sweep_interrupted(agent_result):
            _delivery_settlement.settle(self.delivery, state)


def freeze(gh: GitHubClient, issue: Issue, state: PinnedState) -> DecomposerReplies | None:
    """One read of the thread, frozen for drift and the run; None where it cannot be read."""
    try:
        thread = tuple(gh.comments_after(issue, None, state_comment_id=state.comment_id))
    except Exception:
        log.exception(
            "issue=#%d its parked decomposition thread could not be read; "
            "holding the tick with nothing reset, resumed, or spawned",
            issue.number,
        )
        return None
    replies = _replies_past(thread, state)
    delivery = _prompt_delivery.create_prompt_delivery_snapshot(
        issue_comments=replies,
        max_chars=_UNBOUNDED_EXCERPT,
        retained_ids=frozenset(_comments._orchestrator_ids(state)),
        state=state,
        state_comment_id=state.comment_id,
    )
    if replies:
        delivery = replace(delivery, requirements_revision=_revision_through(issue, state, thread, replies))
    return DecomposerReplies(read=thread, floor=state.get(_pinned_keys.LAST_ACTION_COMMENT_ID), delivery=delivery)


def parked(state: PinnedState) -> bool:
    """Whether the issue stands on a park whose thread a reply may answer."""
    return bool(state.get(_pinned_keys.AWAITING_HUMAN))


def reads_the_thread(issue: Issue, state: PinnedState) -> bool:
    """Whether this tick decides on one frozen read of its thread (`freeze`).

    A park a reply may answer does, and so does an attempt a continuation
    bought that no run has spent yet. So does a manifest correction whose
    launch is still owed (`correction_standing`), but only where a boundary
    stands.
    """
    if parked(state) or _retry_ledger._grant_is_unspent(state):
        return True
    owed = _correction_standing.read(state, issue.number).grants
    return owed and isinstance(state.get(_pinned_keys.LAST_ACTION_COMMENT_ID), int)


def _replies_past(thread: tuple, state: PinnedState) -> list:
    """The replies `human_replies` keeps past the boundary, less a bare run-grant command."""
    floor = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    return [
        seen for seen in _prompt_delivery.human_replies(
            [seen for seen in thread if not isinstance(floor, int) or seen.id > floor],
            frozenset(_comments._orchestrator_ids(state)),
            state_comment_id=state.comment_id,
        )
        if not _run_grant_request._is_bare_command(seen)
    ]


def _quoted(comments: tuple, state: PinnedState, **bound) -> PromptDeliverySnapshot:
    """One stretch of this read as a decompose prompt quotes it, our own posts kept by recorded id.

    Under the excerpt bound every decompose prompt quotes its thread under,
    save where `bound` says otherwise.
    """
    return _prompt_context._thread_delivery(
        comments,
        retained_ids=frozenset(_comments._orchestrator_ids(state)),
        state_comment_id=state.comment_id,
        state=state,
        **bound,
    )


def _revision_through(issue: Issue, state: PinnedState, thread: tuple, replies: list) -> str:
    """The requirements fingerprint of this read through the last reply it delivers."""
    through = max(seen.id for seen in replies)
    return _content_hash._compute_user_content_hash(
        issue, _comments._orchestrator_ids(state), comments=[seen for seen in thread if seen.id <= through],
    )
