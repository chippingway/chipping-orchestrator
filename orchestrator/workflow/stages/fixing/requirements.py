# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The issue requirements accompanying a fixing round's PR feedback."""
from __future__ import annotations

from dataclasses import replace

from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    content_hash as _content_hash,
    messages as _messages,
    prompt_context as _prompt_context,
    prompt_notes as _prompt_notes,
    report_settlement_state as _settlement,
    review_subjects as _review_subjects,
    thread_delivery as _thread_delivery,
)
from orchestrator.workflow.engine.prompt_inputs import Comment, IssueText


def resume_context(
    read: _prompt_context.IssueRequirements, feedback_ids: frozenset[int], state: PinnedState,
) -> str:
    """Include the frozen title and body, and earlier issue guidance the transcript may lack."""
    history = tuple(seen for seen in read.comments if seen.id not in feedback_ids)
    return issue_context(read.issue, _prior_guidance(read, history, state))


def issue_context(issue: IssueText, guidance: list[Comment]) -> str:
    body = _messages._as_blockquote(issue.body or _prompt_notes._NO_BODY)
    sections = [
        f"Address the PR feedback and the current requirements for issue #{issue.number} ({issue.title!r}).",
        body,
    ]
    if guidance:
        quoted = _prompt_context._thread_text(guidance)
        sections.append(f"Issue guidance:\n\n{_messages._as_blockquote(quoted)}")
    return "\n\n".join(sections)


def _prior_guidance(
    read: _prompt_context.IssueRequirements, history: tuple[Comment, ...], state: PinnedState,
) -> list[Comment]:
    guidance = [seen for seen in history if _content_hash._comment_body_for_hash(seen, read.retained_ids) is not None]
    revision = replace(read, comments=history).requirements_revision
    # Routing PR feedback can refresh the drift baseline before the developer sees it.
    report = _settlement.read_current_report(state)
    if report is not None:
        return [] if report.subject.requirements_revision == revision else guidance
    approved = _review_subjects.ReviewSubject.requirements_recorded_in(state.get(_review_subjects.APPROVED_SUBJECT))
    if approved == revision:
        delivered = _thread_delivery.DeliveredThread.read(state)
        return [seen for seen in guidance if not delivered.covers(seen.id)]
    return guidance
