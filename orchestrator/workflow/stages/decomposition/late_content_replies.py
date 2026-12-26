# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which of a human's fresh replies is a requirement, and which is a control.

The classification half of the late content read: this owner reads the
comments `late_content` lets through, one at a time.

Nothing is parsed here. The controls are recognized by the owners that act on
them, asked through those rather than re-read: `engine/messages` for
`/orchestrator continue` and `/orchestrator authorize-oversized <commit>`, and
`engine/run_grant_request` for `/orchestrator add-agent-runs N`. So what each
command MEANS is spelled in one place, and a late reading cannot drift from the
gate that acts on it -- nor from the drift hash, which filters the same three.

What each kind of reply earns is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What the humans
can still change while a candidate is frozen").
"""
from __future__ import annotations

from orchestrator.workflow.engine import messages as _messages, run_grant_request as _run_grant_request
from orchestrator.workflow.stages.decomposition.late_content_models import _LateAuthorization


def _authorization(fresh: list) -> _LateAuthorization | None:
    """The last authorization the fresh replies carry, if any of them is one.

    The last rather than the first, because a batch is read in thread order
    and a human who wrote the command twice meant the second -- a corrected
    commit below a mistyped one is the request, not the line it corrects.

    Whatever was written is carried forward, a malformed commit included.
    What is required here is only that the comment can be NAMED, because the
    record made from it names that comment and an authorization nothing can
    attribute is the one thing that record may not become.
    """
    latest = None
    for issue_comment in fresh:
        named = _messages._authorized_oversized_candidate(issue_comment)
        if named is not None and issue_comment.id > 0:
            latest = _LateAuthorization(
                candidate_sha=named, comment_id=issue_comment.id,
            )
    return latest


def _is_guidance(issue_comment) -> bool:
    """Whether one fresh trusted comment carries something to act on.

    A bare `/orchestrator continue` is not guidance: it is an operator control
    that says to proceed with what is already recorded, and feeding it to an
    agent as a requirement would answer a question with the word "continue".
    A whole-comment `/orchestrator authorize-oversized <commit>` is not
    guidance for the same reason and one of its own: it is a decision about
    the candidate that already exists, so handing it to a developer would
    answer a question about scope with a commit id and re-freeze the very
    change an operator just said may publish. A bare `/orchestrator
    add-agent-runs N` is not guidance either: it widens what the issue may
    spend, which is the run-limit hold's to answer, and handed to a developer
    it would buy a revision over a number. Prose AROUND any of the three is
    guidance, since none is the whole comment then.
    An empty body is not guidance either -- a reaction or an attachment with
    no text in it says nothing a developer could revise against.
    """
    if _messages._is_bare_orchestrator_continue(issue_comment):
        return False
    if _messages._authorized_oversized_candidate(issue_comment) is not None:
        return False
    if _run_grant_request._is_bare_command(issue_comment):
        return False
    return bool((issue_comment.body or "").strip())
