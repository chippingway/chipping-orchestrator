# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Stable requirement fingerprints over issue text and human-authored comments.

What is excluded before hashing, and what a recorded fingerprint is compared
against, is in `docs/state-machine.md#user-content-drift-detection`."""
from __future__ import annotations

import hashlib
from collections.abc import Container

from github.Issue import Issue
from github.IssueComment import IssueComment

from orchestrator.github.comments import is_trusted_author
from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.pinned_wire_format import PINNED_STATE_MARKER
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    messages as _messages,
    run_grant_request as _run_grant_request,
)
from orchestrator.workflow.engine.prompt_inputs import Comment

OBSERVED_USER_CONTENT_HASH = "observed_user_content_hash"


def recorded_revision(state: PinnedState) -> str | None:
    """The fingerprint the issue settled, or the observed one until its first settlement."""
    for key in (_pinned_keys.USER_CONTENT_HASH, OBSERVED_USER_CONTENT_HASH):
        revision = state.get(key)
        if isinstance(revision, str):
            return revision
    return None


def unbaselined(state: PinnedState) -> bool:
    """Whether a record carries neither a settled nor an observed requirements fingerprint."""
    return recorded_revision(state) is None


def _is_hidden_comment(
    issue_comment: IssueComment | Comment, orchestrator_ids: Container[int],
) -> bool:
    """True for comments that never count as user-authored requirements:
    orchestrator markers, orchestrator-authored IDs, bots, and untrusted
    authors. A bot is told by its account type, since it carries no marker or
    id of ours and its scheduled posts would each read as drift."""
    body = issue_comment.body or ""
    if PINNED_STATE_MARKER in body or _comments._ORCH_COMMENT_MARKER in body:
        return True
    comment_id = getattr(issue_comment, "id", None)
    if comment_id is not None and int(comment_id) in orchestrator_ids:
        return True
    user = getattr(issue_comment, "user", None)
    if user is not None and getattr(user, "type", None) == "Bot":
        return True
    return not is_trusted_author(user)


def _is_operator_control(issue_comment: IssueComment | Comment) -> bool:
    """Whether this whole comment is one of the three commands the hash leaves out.

    They are `/orchestrator continue`, `add-agent-runs`, and
    `authorize-oversized`. Any other command is hashed as requirements text is,
    and so is a comment with text on any line beside the command's.
    """
    if _messages._is_bare_orchestrator_continue(issue_comment):
        return True
    if _run_grant_request._is_bare_command(issue_comment):
        return True
    return _messages._authorized_oversized_candidate(issue_comment) is not None


def _comment_body_for_hash(
    issue_comment: IssueComment | Comment, orchestrator_ids: Container[int],
) -> str | None:
    """Return user-authored requirements text, or None for filtered content."""
    if _is_hidden_comment(issue_comment, orchestrator_ids):
        return None
    if _is_operator_control(issue_comment):
        return None
    return issue_comment.body or ""


def _compute_user_content_hash(
    issue: Issue, orchestrator_ids: Container[int], *, comments=None,
) -> str:
    """SHA-256 over title + body + human-authored comments.

    `comments` is a read the caller already holds, hashed in place of the
    thread's own: a frozen reply batch fingerprints the requirements as of
    that one read rather than as of a second one taken beside it.
    """
    return _hash_requirements(
        issue.title or "",
        issue.body or "",
        issue.get_comments() if comments is None else comments,
        orchestrator_ids,
    )


def _hash_requirements(
    title: str, body: str, comments, orchestrator_ids: Container[int],
) -> str:
    """The user-content hash of a title, a body, and a comment batch already read.

    `_compute_user_content_hash` reads the title and body off the issue as it
    hashes. A caller that took them already -- to digest them for something
    of its own -- hands the same values in here, so its digest and this hash
    describe one title and one body rather than two reads an edit could land
    between. What is filtered out is exactly what that entry point filters.
    """
    parts = [title, body]
    for issue_comment in comments:
        comment_body = _comment_body_for_hash(issue_comment, orchestrator_ids)
        if comment_body is not None:
            parts.append(comment_body)
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()
