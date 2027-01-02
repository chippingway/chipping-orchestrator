# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One read of a parked thread, and everything a resume owes what it found.

An awaiting-human resume asks the same thread two questions -- what the
developer is handed, and what the issue may record as answered -- and the two
have to be about one batch (`prompt_context._delivered_thread` says why). So the
read is taken here, once, and what it produces is the batch both questions are
answered from. What may be in it, and when it is settled, are in
`docs/state-machine.md#user-content-drift-detection`.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from github.Issue import Issue

from orchestrator.agents.models import AgentResult, is_shutdown_sweep_interrupted
from orchestrator.github.client import GitHubClient
from orchestrator.github.comments import filter_trusted
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import state as _base_sync_state
from orchestrator.workflow.engine import (
    conversation_prompts as _conversation_prompts,
    delivery_fields as _delivery_fields,
    delivery_records as _delivery_records,
    delivery_settlement as _delivery_settlement,
    messages as _messages,
    prompt_context as _prompt_context,
    prompt_delivery as _prompt_delivery,
)
from orchestrator.workflow.stages.implementing import (
    late_command as _late_command,
    late_measurement_reply as _late_measurement_reply,
    parked_replies as _parked_replies,
)

# The followup quotes only the replies the record names fully delivered, so a bound would drop any it cut.
_UNBOUNDED_EXCERPT = None

# What a batch nobody may consume carries in place of a delivery: no input was
# evaluated, so there is nothing for a settlement to advance.
_DELIVERED_NOTHING = _prompt_delivery.create_prompt_delivery_snapshot(entries=())

# What `_continue_command_action` answers for a batch the retry classifier
# leaves to the ordinary resume: no command on it, or a command somebody wrote
# real guidance beside.
_PASSTHROUGH = "passthrough"


@dataclass(frozen=True)
class _ReplyBatch:
    """The replies one resume delivers, and the record of that delivery.

    `comments` are the replies the prompt is built from, selected by the ids `delivery` names delivered.

    `reserved` is a batch a command road owns. It is not an empty batch: there
    IS a reply, and what it says is a decision only the road that classifies
    this park may act on, so nothing of it may be consumed.

    `state` is the pinned state the batch was cut by, carried rather than
    passed in again: a batch settled onto some other reading of the same issue
    would ratchet a watermark past comments it never saw.

    `regrounding` is the whole conversation as of that same read, for the
    fresh spawn a retired session turns a resume into. Our own comments stay
    in it by recorded id -- an agent reading the answers without the questions
    is re-grounded on half a thread -- and a bare `/orchestrator add-agent-runs`
    stays out of it, as it stays out of the delivery. `retrying` is the same
    conversation less the replies this batch delivers, for the explicit
    `/orchestrator continue` retry: that road consumes the bare commands and
    hands the developer the orchestrator's retry prompt instead, so quoting
    them would hand the agent the command as the last thing a human said.

    `read` is that one read itself, the whole thread, and `floor` the watermark
    the replies were cut above (`answered`).
    """

    state: PinnedState
    delivery: _delivery_records.PromptDeliverySnapshot
    comments: tuple
    regrounding: _delivery_records.IssuePromptDelivery
    retrying: _delivery_records.IssuePromptDelivery
    reserved: bool = False
    read: tuple = ()
    floor: int | None = None

    @property
    def followup(self) -> str:
        """The resume prompt, quoting each delivered reply that is not empty."""
        return _conversation_prompts._build_human_reply_followup(
            list(self.comments),
        )

    @property
    def answered(self) -> tuple:
        """What the park had already read: the comments at or below `floor`, none where it has read nothing."""
        if not isinstance(self.floor, int):
            return ()
        return tuple(seen for seen in self.read if seen.id <= self.floor)

    @classmethod
    def delivering(
        cls,
        state: PinnedState,
        delivery: _delivery_records.PromptDeliverySnapshot,
        quoted: tuple,
        *,
        read: _prompt_context.IssueRequirements,
    ) -> _ReplyBatch:
        """This batch, with both conversations a fresh spawn is re-grounded on.

        Both off the one read the batch came from, and both cut by
        `for_the_developer`.

        The delivery record names the requirements revision it answers as
        well: the fingerprint of this read through the last reply it delivers.
        """
        spoken = cls.for_the_developer(read.comments, state)
        delivered_ids = {seen.id for seen in quoted}
        regrounding, retrying = (
            read.delivery(issue_comments=conversation)
            for conversation in (
                spoken,
                [seen for seen in spoken if seen.id not in delivered_ids],
            )
        )
        through = max(delivered_ids, default=0)
        return cls(
            state,
            replace(delivery, requirements_revision=read.revision(through)) if delivered_ids else delivery,
            quoted,
            regrounding,
            retrying=retrying,
            read=read.comments,
            floor=state.get(_pinned_keys.LAST_ACTION_COMMENT_ID),
        )

    @classmethod
    def for_the_developer(cls, read: list, state: PinnedState) -> list:
        """The comments of one read a developer may be handed as prose.

        `parked_replies._answering`'s cut, less the command that ends a standing
        authorization park: a control only the park's own road may act on, which
        reaches no prompt whether or not something written after it demoted it.
        """
        return [
            seen for seen in _parked_replies._answering(read)
            if not _late_command._reserved_for_the_park(seen, state)
        ]

    def settle(self) -> tuple:
        """Record this batch as consumed, forward only and idempotently.

        Only the surface this batch was read from advances -- the issue
        thread -- so unseen pull-request feedback is left for the scan that
        owns it rather than skipped by a maximum taken across both.
        """
        return _delivery_settlement.settle(self.delivery, self.state)


def _freeze(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    *,
    continue_claimed: bool = False,
) -> _ReplyBatch:
    """Read this parked thread once and freeze what a resume may do with it.

    ONE fetch, for the whole thread, and everything below is cut from it, the
    pinned state comment taken out by its identity (`comments_after`).

    The delivery is cut FIRST, and every reservation but the authorization
    park's is asked of it. Which
    batch a command road owns is the same question as which batch a developer
    would be handed: a park notice of ours standing above a bare command, or a
    marker somebody pasted over one, is out of the delivered replies, and a
    classifier reading it as prose would pass the command through to a resume
    that spends it as guidance.

    `continue_claimed` says the parked-continue road already looked at an
    EARLIER read, so a bare command landing after it is in this batch and in
    nobody else's. The authorization park's command is asked of the last reply
    as that park reads its thread (`_last_word_reserved`): a marker somebody
    pasted over the command is still a reply that demotes it.
    """
    read = _prompt_context.IssueRequirements.read(
        issue, state, comments=gh.comments_after(issue, None, state_comment_id=state.comment_id),
    )
    unclaimed = [
        seen for seen in filter_trusted(_since(read.comments, state))
        if seen.id not in read.retained_ids
    ]
    delivery = _prompt_delivery.create_prompt_delivery_snapshot(
        issue_comments=_ReplyBatch.for_the_developer(unclaimed, state),
        max_chars=_UNBOUNDED_EXCERPT,
        retained_ids=read.retained_ids,
        state=state,
        state_comment_id=state.comment_id,
    )
    quoted = _quoted(unclaimed, delivery)
    if (
        _reserved_elsewhere(quoted, state, continue_claimed=continue_claimed)
        or _last_word_reserved(unclaimed, state)
    ):
        empty = read.delivery(entries=())
        return _ReplyBatch(
            state, _DELIVERED_NOTHING, (), empty, empty, reserved=True,
            read=read.comments, floor=state.get(_pinned_keys.LAST_ACTION_COMMENT_ID),
        )
    return _ReplyBatch.delivering(
        state, delivery, quoted, read=read,
    )


def _since(thread: list, state: PinnedState) -> list:
    """The slice of one whole-thread read that is past the park's watermark."""
    watermark = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    if not isinstance(watermark, int):
        return list(thread)
    return [seen for seen in thread if seen.id > watermark]


def _reserved_elsewhere(
    quoted: tuple, state: PinnedState, *, continue_claimed: bool,
) -> bool:
    """Whether a road other than this resume owns the whole of this batch.

    Read off the DELIVERED batch, because that is the batch the delivery
    beside this one would spend, and the two have to be one reading.
    """
    replies = list(quoted)
    if _late_measurement_reply._reserved_for_the_measurement_park(replies, state):
        return True
    park_reason = state.get(_pinned_keys.PARK_REASON)
    if not continue_claimed or park_reason in _base_sync_state._AUTO_REBASE_PARK_REASONS:
        return False
    return _messages._continue_command_action(replies, park_reason) != _PASSTHROUGH


def _last_word_reserved(unclaimed: list, state: PinnedState) -> bool:
    """Whether the authorization park's own road owns the last reply here.

    Asked of the replies the ID LEDGER leaves less an answered run-grant
    command: a grant left last would hide a command written above it.
    """
    spoken = _parked_replies._answering(unclaimed)
    return bool(spoken) and _late_command._reserved_for_the_park(spoken[-1], state)


def _quoted(
    read: list, delivery: _delivery_records.PromptDeliverySnapshot,
) -> tuple:
    """The comments behind the delivered half of one snapshot, in thread order.

    Selected by the ids the snapshot recorded rather than re-filtered, so the
    prompt quotes no reply the record left out, and only an empty one it names goes unquoted.
    """
    delivered_ids = {
        entry.id
        for entry in delivery.delivered_inputs(_delivery_fields.SURFACE_ISSUE_THREAD)
    }
    return tuple(seen for seen in read if seen.id in delivered_ids)


def _counts_as_delivered(agent_result: AgentResult, paused: bool) -> bool:
    """Whether this outcome counts the batch it was resumed on as delivered.

    A held return (`paused`), a shutdown-killed run, and a launch that was
    refused never do. Everything else does, whatever it came back with -- a
    timeout, an empty message, a question -- because a process was started on
    the prompt carrying those replies.
    """
    if paused or is_shutdown_sweep_interrupted(agent_result):
        return False
    return agent_result.invoked
