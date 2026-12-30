# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Trust policy for GitHub-authored content, and which comments on a thread are ours.

Whose comments may drive the workflow is the allowlist policy of
`docs/security.md#comment-trust-boundary-allowed_issue_authors`, decided here.
The low-level readers (`GitHubClient.comments_after`, the PR comment /
review readers) apply none of it. Callers that want the allowlist applied filter
their result through `filter_trusted`, or gate a single author on
`is_trusted_author`.

`authored_by_us` and the `carries_own_marker` built on it answer a different
question: whether the account this orchestrator posts as wrote a comment. What
a receipt claims, and why its text alone does not make it ours, are in
`docs/security.md#the-snapshot-ref-namespace`.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from orchestrator import config

# What every hidden receipt this orchestrator writes begins with.
RECEIPT_MARKER_PREFIX = "<!--orchestrator-"

# What the comments `workflow/engine/comments` posts are stamped with. It is
# defined below that layer because a GitHub-layer owner rendering a whole
# comment body -- a developer report -- has to write it too.
ORCHESTRATOR_COMMENT_MARKER = "<!--orchestrator-comment-->"


def _allowed_logins(allowed: Iterable[str] | None) -> set[str]:
    """Lower-cased allowlist set, defaulting to `config.ALLOWED_ISSUE_AUTHORS`.

    Falsy entries are dropped so a stray empty string in the configured
    tuple cannot match a user whose login failed to load (empty login).
    """
    if allowed is None:
        allowed = config.ALLOWED_ISSUE_AUTHORS
    return {login.lower() for login in allowed if login}


def is_trusted_author(
    user: Any, *, allowed: Iterable[str] | None = None
) -> bool:
    """True if `user` may supply workflow-driving content.

    An empty allowlist trusts everyone. A populated
    allowlist trusts only logins it contains, compared case-insensitively;
    a missing user or empty login is untrusted. Bot / App accounts follow
    the same rules: a populated allowlist trusts one only when it lists its login.
    """
    allowed_lower = _allowed_logins(allowed)
    if not allowed_lower:
        return True
    login = getattr(user, "login", None) or ""
    return login.lower() in allowed_lower


def filter_trusted[CommentT](
    comments: Iterable[CommentT], *, allowed: Iterable[str] | None = None
) -> list[CommentT]:
    """Keep only comments whose author is trusted (see `is_trusted_author`).

    Each item is any object exposing a `.user` attribute. Input order is
    preserved. An empty allowlist keeps every item.
    """
    allowed_lower = _allowed_logins(allowed)
    if not allowed_lower:
        return list(comments)
    return [
        comment for comment in comments
        if is_trusted_author(getattr(comment, "user", None), allowed=allowed_lower)
    ]


def carries_reserved_marker(written: Any) -> bool:
    """Whether text somebody else wrote carries a receipt marker of OURS.

    The other half of `carries_own_marker`, asked of content BEFORE it is
    embedded rather than of a thread after it is read back: once this account
    has posted it, its author no longer tells the two apart either.

    Anything that is not text carries nothing, so a missing field answers no
    rather than raising.
    """
    return isinstance(written, str) and RECEIPT_MARKER_PREFIX in written


def authored_by_us(comment: Any, *, bot_login: str | None) -> bool:
    """Whether the account this orchestrator posts as wrote a comment.

    The author half of a receipt read off a thread, spelled once because the
    receipts differ and the rule does not.

    A client with no authenticated login of its own answers True. There is
    nothing to compare against there, so the content is the whole of what can
    be checked. The pinned-state read refuses that fallback and authenticates
    no comment without a login (`github.pinned_admission`): its answer is the
    durable state itself rather than a receipt for one effect.
    """
    if bot_login is None:
        return True
    author = getattr(getattr(comment, "user", None), "login", None)
    return author == bot_login


def carries_own_marker(
    comments: Iterable[Any], marker: str, *, bot_login: str | None,
) -> bool:
    """Whether one of these comments is OURS and carries `marker`.

    Both halves are required. The marker says which effect the comment is the
    receipt for, and it has to be scoped by its caller to the one episode it
    belongs to -- a marker shared across episodes reads a previous one's
    receipt as this one's. The author says the receipt is ours
    (`authored_by_us`).
    """
    return any(
        marker in (getattr(comment, "body", "") or "")
        and authored_by_us(comment, bot_login=bot_login)
        for comment in comments
    )
