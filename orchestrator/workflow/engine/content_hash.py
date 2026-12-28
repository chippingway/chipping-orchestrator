# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Stable requirement fingerprints over issue text and human-authored comments.

Pinned records, orchestrator output, bots, untrusted authors, and whole-comment
operator commands are excluded before hashing. There is one algorithm: a
recorded fingerprint that this one does not reproduce over a thread is no
reading of that thread, whichever producer wrote it.
A caller that already read the title and body for a digest of its own hashes
those same values, so an edit landing between two reads cannot split them, and
a split's seed hashes the title and body its child's create answered, with no
comment, as that child's first baseline."""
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
    """Whether a record carries neither a settled nor an observed requirements fingerprint.

    A split child reaching `ready` needs one of those readings to establish
    the requirements it was created with. Without it, the child is decomposed
    again before its current requirements can become a baseline.
    """
    return recorded_revision(state) is None


def _is_hidden_comment(
    issue_comment: IssueComment | Comment, orchestrator_ids: Container[int],
) -> bool:
    """True for comments that never count as user-authored requirements:
    orchestrator markers, orchestrator-authored IDs, bots, and untrusted
    authors."""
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
    """Whether this whole comment is a command rather than requirements text.

    A bare `/orchestrator continue` is the retry a parked stage offered: each
    stage answers it deliberately, and a hash counting it would route the
    nudge through generic "issue body/content changed" drift handling instead.
    A run grant and an oversized authorization are filtered for the same
    reason, sharpest for the authorization: the tick that reads one answers
    it and then hands the SAME issue on -- to the stage below on a grant, and
    to the stage an authorized publication continues at on the other -- so a
    hash counting it would meet that handler as a body edit that never
    happened, resuming a developer where a reviewer was owed a round or over
    the very commit an operator just authorized.

    Bare is the whole test. A comment carrying a command ALONGSIDE guidance is
    guidance: it moves the hash, and the drift road that opens is how those
    words reach the agent that has to act on them.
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

    Used by `_detect_user_content_change` so the orchestrator can react
    when a human edits the issue body or adds acceptance criteria after
    the workflow has already picked it up.

    Non-human content is filtered eight ways:

    * pinned-state comment by `PINNED_STATE_MARKER`;
    * orchestrator-posted comments by `_ORCH_COMMENT_MARKER` embedded in
      the body (id-cap-resistant -- the marker stays on the GitHub side
      forever even after the comment's id has been evicted from
      `orchestrator_comment_ids`);
    * legacy orchestrator comments (posted before the marker was
      introduced) by id from `orchestrator_comment_ids`;
    * third-party Bot / App accounts (Dependabot, Renovate, CI bots, ...)
      by GitHub's `user.type == "Bot"` flag. These accounts cannot be
      filtered by the id-list or marker because we never post them, and
      they post structurally (e.g. weekly Dependabot bumps) which would
      otherwise re-trigger drift detection every time they post.
    * untrusted authors by `is_trusted_author` against
      `ALLOWED_ISSUE_AUTHORS`. This keeps an outsider's comment from
      shifting the hash and re-triggering drift (and the re-decompose /
      dev-resume it drives) on a public repo.
    * a bare `/orchestrator continue` operator command by
      `_is_bare_orchestrator_continue`. The command is an operator control,
      not requirements content: counting it would shift the hash and route
      the nudge through generic "issue body/content changed" drift handling
      instead of the stage's intentional session-limit retry.
      A comment carrying the command ALONGSIDE genuine guidance is NOT bare,
      so it still shifts the hash and drives the normal drift/resume path.
    * the two other whole-comment operator commands -- `/orchestrator
      add-agent-runs N` and `/orchestrator authorize-oversized <commit>` --
      which `_is_operator_control` filters beside the bare continue, and says
      why.

    The orchestrator's OWN comments are dropped by marker/id (above),
    never by login, so a PAT shared with a human reviewer's account does
    not swallow that reviewer's real comments as bot noise. The allowlist
    filter is a separate, opt-in login gate: an operator who enables it is
    expected to list the reviewer login they post under.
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

    A split's seed hands in the title and body its child's create answered
    and no comment at all -- what the drift check reads off that child while
    nobody has edited it -- so the baseline it records is the content the
    child was created with (`stages/decomposition/child_baseline`).
    """
    parts = [title, body]
    for issue_comment in comments:
        comment_body = _comment_body_for_hash(issue_comment, orchestrator_ids)
        if comment_body is not None:
            parts.append(comment_body)
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()
