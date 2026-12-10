# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Issue and comment values shared by prompt rendering and requirements hashing.

`_prompt_comment_chunk` renders a comment admitted by author trust or its
retained orchestrator id for a conversation excerpt.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from github.Issue import Issue

from orchestrator.github.comments import filter_trusted, is_trusted_author
from orchestrator.observability.analytics.observations.assessments import DeliveredFindings

_NO_RETAINED_IDS: frozenset[int] = frozenset()


@dataclass(frozen=True, slots=True)
class _Author:
    login: str
    type: str | None

    @classmethod
    def read(cls, user) -> _Author | None:
        if user is None:
            return None
        login = getattr(user, "login", None) or ""
        return cls(login, getattr(user, "type", None))


@dataclass(frozen=True, slots=True)
class Comment:
    """The comment fields used to classify, quote, fingerprint, and settle feedback."""

    id: int
    body: str
    user: _Author | None
    created_at: datetime | None
    state: str

    @classmethod
    def read(cls, comment) -> Comment:
        if isinstance(comment, cls):
            return comment
        return cls(
            getattr(comment, "id", 0), getattr(comment, "body", None) or "",
            _Author.read(getattr(comment, "user", None)),
            getattr(comment, "created_at", None) or getattr(comment, "submitted_at", None),
            getattr(comment, "state", ""),
        )

    @classmethod
    def read_all(cls, comments) -> tuple[Comment, ...]:
        return tuple(map(cls.read, comments))

    @classmethod
    def trusted(cls, comments) -> list[Comment]:
        return filter_trusted(cls.read_all(comments))


@dataclass(frozen=True, slots=True)
class IssueText:
    number: int
    title: str
    body: str

    @classmethod
    def read(cls, issue: Issue) -> IssueText:
        return cls(issue.number, issue.title or "", issue.body or "")


@dataclass(frozen=True, slots=True)
class DeveloperPrompt:
    """One attempt's prompt, the requirements its conversation received, and the change request it delivered.

    `findings` is set on a handed request's fix, its replacement session, its
    `/orchestrator continue` replay, and their continuations; None elsewhere.
    """

    text: str
    requirements_revision: str | None
    findings: DeliveredFindings | None = None


def _prompt_comment_chunk(
    issue_comment: object, retained_ids: frozenset = _NO_RETAINED_IDS,
) -> str | None:
    """Format one non-state issue comment for an agent prompt, or drop it.

    `retained_ids` are comment ids this orchestrator recorded at the moment it
    posted them, so a body they name is one it wrote itself and is kept
    whatever the allowlist says about the account the token belongs to. That
    matters for a prompt rebuilding a conversation the orchestrator is half of:
    with `ALLOWED_ISSUE_AUTHORS` set and the bot's own login absent from it --
    the shape a deployment lands on by writing down only its humans -- an
    agent would otherwise read the answers without the questions they answer.

    Recorded ids are the only admissible evidence here. The `_ORCH_COMMENT_MARKER`
    that identifies the same comments to the scans that DROP them is an HTML
    comment anyone can paste, which is harmless when it only silences the
    pasted comment and an allowlist bypass when it admits one.
    """
    body = getattr(issue_comment, "body", None) or ""
    if "<!--orchestrator-state" in body:
        return None
    user = getattr(issue_comment, "user", None)
    posted_here = getattr(issue_comment, "id", None) in retained_ids
    if not (posted_here or is_trusted_author(user)):
        return None
    login = getattr(user, "login", None) or "user"
    return f"@{login}: {body}"
