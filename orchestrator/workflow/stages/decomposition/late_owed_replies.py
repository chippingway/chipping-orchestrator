# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The trusted replies an adjudication still owes a whole quote.

Replies consumed on an adjudication's behalf are recorded as OWED, by
comment id, on the generation itself, and every late run quotes them whole
beside the bounded excerpt until one has actually answered them. Which roads
owe a reply and which runs repay it are in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What the humans
can still change while a candidate is frozen").
"""
from __future__ import annotations

from dataclasses import replace

from github.Issue import Issue

from orchestrator.workflow.engine import prompt_context as _prompt_context, prompt_inputs as _inputs
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.decomposition.late_models import _LateContext

_OWED_HEADER = (
    "Replies this adjudication has to answer, quoted whole -- the "
    "conversation above is only its most recent part:"
)


def _owe(context: _LateContext, replies) -> None:
    """Record these replies as owed a whole quote, beside any already owed.

    In memory only, like the consumption it rides: the caller's own write is
    what makes the debt durable, in the same write as the baselines that now
    count the replies as read.
    """
    owed = context.generation.owed_replies
    added = tuple(reply.id for reply in replies if reply.id not in owed)
    if added:
        context.generation = replace(
            context.generation, owed_replies=owed + added,
        )


def _repaid(context: _LateContext) -> None:
    """Record that the run whose answer is being recorded has answered every owed reply.

    In memory as well: it lands with the write that records that answer, so a
    run nobody reconciles -- one a pause or a shutdown ended -- leaves the debt
    exactly where it was.
    """
    if context.generation.owed_replies:
        context.generation = replace(context.generation, owed_replies=())


def _conversation(generation: LateGeneration, issue: Issue) -> str:
    """The conversation an adjudicator is handed: the excerpt, then what is owed.

    One read of the thread for both, so a reply quoted whole is the same
    comment the excerpt was cut from. Each owed reply goes through the same
    trust filter the excerpt applies, so an author the allowlist has dropped
    since is not quoted on the strength of an id recorded before.
    """
    read = list(issue.get_comments())
    excerpt = _prompt_context._thread_text(read)
    owed = [
        _inputs._prompt_comment_chunk(issue_comment)
        for issue_comment in read
        if issue_comment.id in generation.owed_replies
    ]
    quoted = [chunk for chunk in owed if chunk is not None]
    if not quoted:
        return excerpt
    return _prompt_context._SECTION_SEP.join((excerpt, _OWED_HEADER, *quoted))
