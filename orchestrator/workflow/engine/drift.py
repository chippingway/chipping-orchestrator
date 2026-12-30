# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Detect requirement changes against the recorded baseline.

The content_hash owner defines which text is human guidance. This owner persists
the first baseline, compares a reading against it, and builds the prompt that
resumes implementation with the changed text. A recorded baseline is compared
with the current fingerprint, also with that of what a park had read where the
caller hands it in (`answered`), and with nothing else: one neither reproduces
is the drift it reads as, whoever wrote it, and nothing here rewrites it.

What each stage does about a drift, what a missing baseline means, and why
`workflow:blocked` compares nothing, is in
`docs/state-machine.md#user-content-drift-detection`."""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    content_hash as _content_hash,
    messages as _messages,
    prompt_notes as _prompt_notes,
)
from orchestrator.workflow.engine.prompt_inputs import IssueText
from orchestrator.workflow.state import WorkflowLabel


def _detect_user_content_change(
    gh: GitHubClient, issue: Issue, state: PinnedState, *, answered=None, reading=None,
) -> str | None:
    """Return the new hash if the requirements fingerprint drifted from the
    prior stored value, or None when unchanged.

    An issue whose workflow label reads `workflow:blocked` answers None with
    nothing hashed, staged, or written.

    On the FIRST call for an issue (no prior hash in pinned state), persist
    the current value via `gh.write_pinned_state` immediately -- unless a
    stage recorded the reading it acted on as `observed_user_content_hash`,
    which then stands in for the missing baseline: the current value is
    persisted only where it still matches, and is otherwise reported as drift,
    save as `answered` allows.

    `answered` is what a park waiting on a human had already read -- the
    frozen comments at or below its watermark. Where they still reproduce the
    recorded fingerprint, the change is the replies' and the answer is None.

    `reading` is a read of the thread the caller already holds: the fingerprint
    is taken off it, and a first baseline, or one the observed reading
    confirmed, is staged on `state` and written by nobody here: only the
    caller's own checkpoint lands it.
    """
    if gh.workflow_label(issue) == WorkflowLabel.BLOCKED:
        return None
    orchestrator_ids = _comments._orchestrator_ids(state)
    current = _content_hash._compute_user_content_hash(issue, orchestrator_ids, comments=reading)
    changed = compare_requirements_revision(gh, issue, state, requirements_revision=current, persist=reading is None)
    if changed is None or answered is None:
        return changed
    answered_revision = _content_hash._compute_user_content_hash(issue, orchestrator_ids, comments=answered)
    return None if answered_revision == _content_hash.recorded_revision(state) else changed


def compare_requirements_revision(
    gh: GitHubClient, issue: Issue, state: PinnedState, *, requirements_revision: str, persist: bool = True,
) -> str | None:
    """`requirements_revision` where it drifted from the recorded one, else None; a first reading becomes the baseline.

    None on `workflow:blocked` too, with nothing staged. The baseline is written
    only under `persist`, and otherwise staged on `state`.
    """
    if gh.workflow_label(issue) == WorkflowLabel.BLOCKED:
        return None
    prior = _content_hash.recorded_revision(state)
    if prior is not None and prior != requirements_revision:
        return requirements_revision
    if state.get(_pinned_keys.USER_CONTENT_HASH) != requirements_revision:
        state.set(_pinned_keys.USER_CONTENT_HASH, requirements_revision)
        if persist:
            gh.write_pinned_state(issue, state)
    return None


def _build_user_content_change_prompt(
    issue: IssueText, comments_text: str,
) -> str:
    """Resume prompt that quotes the updated title, body, AND the current
    conversation so the dev session can re-evaluate against the new
    requirements.

    Including the comments thread matters because the hash also drifts when the
    human adds acceptance criteria as a NEW comment (not just a body edit), and
    quoting only title/body would leave the dev unaware of the new comment
    it's supposed to react to.
    """
    title = (issue.title or "").strip() or f"#{issue.number}"
    body = (issue.body or "").strip() or _prompt_notes._NO_BODY
    quoted = _messages._as_blockquote(body)
    convo = comments_text or _prompt_notes._NO_PRIOR_COMMENTS
    return (
        "The human edited the issue while you were working on it. Re-read the "
        "updated title, body, and conversation below, decide whether your "
        "existing work still satisfies the new requirements, and COMMIT any "
        "additional changes needed in your current worktree. Do NOT push -- "
        "the orchestrator pushes and re-runs the reviewer.\n\n"
        f"Updated issue title: {title!r}\n\n"
        f"Updated issue body:\n\n{quoted}\n\n"
        f"Conversation so far:\n{convo}\n\n"
        f"{_prompt_notes._COMMIT_STYLE_NOTE}\n\n"
        f"{_prompt_notes._DEVELOPER_REPORT_NOTE}\n\n"
        "If you committed a change, or your report has to change to answer "
        "the edit, end with a report outcome. If instead your existing commits "
        "already satisfy the new requirements, no further code change is "
        "needed, and nothing your report says has to change, end your final "
        "message with EXACTLY this marker, alone on its own line:\n\n"
        "  ACK: <one-line justification>\n\n"
        "Use `ACK:` ONLY when you are certain the existing work covers the "
        "edit -- the orchestrator treats it as an explicit acknowledgement "
        "and stays on the current label without parking -- and never in the "
        "same message as a report outcome. If you have a "
        "clarification question or are unsure, do NOT use `ACK:`; reply "
        "with the question and the orchestrator will park awaiting a human "
        "reply (same as a regular agent question).\n\n"
        f"{_prompt_notes._FOREGROUND_ONLY_NOTE}"
    )
