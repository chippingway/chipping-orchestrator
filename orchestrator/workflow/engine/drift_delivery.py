# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The prompt a requirements edit is answered with, and its record.

One read of the thread answers both questions a resume asks it -- what the
developer is quoted, and what the issue may mark answered. What that record may
be settled from, and why a prompt over an open pull request's two surfaces
leaves the cursor they share to a merged walk, is in
`docs/state-machine.md#user-content-drift-detection`.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    comments as _comments,
    delivery_fields as _delivery_fields,
    delivery_records as _delivery_records,
    drift as _drift,
    prompt_context as _prompt_context,
    prompt_delivery as _prompt_delivery,
)

# What a surface a prompt quotes ENTIRE is recorded under: no bound at all, so
# the record can name no omission the prompt did not make.
_UNBOUNDED_EXCERPT = None

# The heading the pull request's own comments are quoted under, so a developer
# reading one prompt can tell which surface a comment was written on.
_PR_CONVERSATION_HEADING = "Unread PR conversation comments:"

# The paragraph break the prompt builders assemble their sections with.
_SECTION_SEP = "\n\n"


@dataclass(frozen=True)
class _DriftPrompt:
    """The prompt one requirements edit is answered with, and its record.

    `text` is what the developer is handed and `delivery` names the very
    comments that text is made of, for whoever disposes the run to settle.
    """

    delivery: _delivery_records.IssuePromptDelivery
    text: str


def _drift_resume_prompt(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    *,
    answering: frozenset | None = None,
) -> _DriftPrompt:
    """Freeze what a dev resume is told about a requirements edit; `answering` is `_delivered_thread`'s."""
    delivery = _prompt_context._delivered_thread(
        gh, issue, state, answering=answering,
    )
    return _DriftPrompt(
        delivery,
        _drift._build_user_content_change_prompt(delivery.issue_text, delivery.rendered_text),
    )


def _pr_drift_resume_prompt(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    pr_conversation: list,
) -> _DriftPrompt:
    """Freeze what a resume on an open pull request is told about an edit.

    Two surfaces, one record. The bounded issue excerpt comes first and the
    pull request's unread conversation below it.

    `pr_conversation` is the caller's own read of the surface it owns, already
    stripped of this orchestrator's posts. It is handed over rather than read
    here because the cursor it was taken against is the caller's too, and a
    second read minutes later carries a comment the settlement never saw.

    A road settles this record through `_settled_half`: settled whole, it could
    write the cursor the two surfaces SHARE.
    """
    issue_side = _prompt_context._delivered_thread(gh, issue, state)
    appended = _delivered_pr_conversation(pr_conversation, state)
    quoted = _both_surfaces(issue_side, appended)
    return _DriftPrompt(
        replace(
            issue_side, entries=issue_side.entries + appended.entries,
            rendered_text=quoted,
        ),
        _drift._build_user_content_change_prompt(issue_side.issue_text, quoted),
    )


def _settled_half(record: _delivery_records.PromptDeliverySnapshot) -> _delivery_records.PromptDeliverySnapshot:
    """The half of a two-surface record its road settles from: the issue thread's, with the requirements revision.

    What it names on the pull request's conversation is left to the walk
    that carries the shared cursor, so nothing settled from this half writes
    that cursor.
    """
    return replace(record, entries=record.surface_provenance(_delivery_fields.SURFACE_ISSUE_THREAD))


def _delivered_pr_conversation(
    pr_comments: list, state: PinnedState,
) -> _delivery_records.PromptDeliverySnapshot:
    """The record of the PR-conversation comments a prompt appends WHOLE.

    What the trust filter refuses stays as a refused entry, which the walk that
    carries the cursor may cross
    (`docs/state-machine.md#user-content-drift-detection`).
    """
    return _prompt_delivery.create_prompt_delivery_snapshot(
        pr_conversation_comments=pr_comments,
        max_chars=_UNBOUNDED_EXCERPT,
        retained_ids=frozenset(_comments._orchestrator_ids(state)),
        state=state,
    )


def _quoted_back(thread: list, conversation: list, state: PinnedState) -> _delivery_records.PromptDeliverySnapshot:
    """The record of the comments a two-surface prompt quoted, read back by a recovery, for the cursor carry alone.

    Each surface's comments are the ones inside the stretch its capture froze
    of it, every one of which that prompt quoted or nobody is owed, so both
    are recorded WHOLE. Not a record to settle from -- the
    frozen reading is, whose bound holds the reply boundary below what the
    excerpt cut.
    """
    return _prompt_delivery.create_prompt_delivery_snapshot(
        issue_comments=thread,
        pr_conversation_comments=conversation,
        max_chars=_UNBOUNDED_EXCERPT,
        retained_ids=frozenset(_comments._orchestrator_ids(state)),
        state=state,
    )


def _both_surfaces(
    issue_side: _delivery_records.PromptDeliverySnapshot,
    appended: _delivery_records.PromptDeliverySnapshot,
) -> str:
    """The conversation two surfaces make, in the order the prompt reads it.

    Rendered off the records themselves rather than off the comment lists, so
    the text cannot quote a comment the record left out or omit one it names delivered.
    """
    lines = [
        entry.rendered_line
        for entry in appended.delivered_inputs(_delivery_fields.SURFACE_PR_CONVERSATION)
    ]
    if not lines:
        return issue_side.rendered_text
    prefix = (
        f"{issue_side.rendered_text}{_SECTION_SEP}"
        if issue_side.rendered_text else ""
    )
    block = _SECTION_SEP.join(lines)
    return f"{prefix}{_PR_CONVERSATION_HEADING}{_SECTION_SEP}{block}"
