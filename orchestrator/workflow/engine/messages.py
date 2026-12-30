# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What an `ACK:` line and the two operator commands read here say,
and the forms quoted text and a capped list of paths are rendered in.

Nothing here posts a comment or writes pinned state.

Only the SYNTAX of `/orchestrator authorize-oversized <commit>` is here. What it means is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("Authorizing one oversized
candidate to publish").
"""
from __future__ import annotations

import re
from collections.abc import Sequence

_DRIFT_ACK_RE = re.compile(r"^\s*ACK:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)

_CONTINUE_PARK_REASONS = frozenset((
    "agent_execution_failed",
    "agent_silent",
    "agent_timeout",
))

_ORCHESTRATOR_CONTINUE_RE = re.compile(
    r"^[ \t]*/orchestrator[ \t]+continue[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)

# The command that publishes one oversized candidate a human has read, as a
# whole line. Anchored at both ends like the continue above it, and matched
# against the whole comment by the reader below, so a park notice spelling it
# out inside a sentence is never read back as somebody's authorization.
_AUTHORIZE_OVERSIZED_RE = re.compile(
    r"^[ \t]*/orchestrator[ \t]+authorize-oversized"
    r"(?P<candidate>[ \t]+[^\r\n]*?)?[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)


def _as_blockquote(text: str) -> str:
    """Render `text` as a Markdown blockquote (each line prefixed with `> `)."""
    prefixed = text.replace("\n", "\n> ")
    return f"> {prefixed}"


def _capped_paths(
    paths: Sequence[str], *, cap: int, joiner: str, closing: str, bullet: str = "",
) -> str:
    """The first `cap` of `paths`, each in backticks behind `bullet`, joined by
    `joiner`; when more were given, `closing` with their count in its `{}` is
    joined after them. A path is rendered as given, a backtick or a newline in
    it included. No paths render as the empty string. Each caller passes its
    own cap, joiner, and closing words, because a reply reader may know a
    notice by them.
    """
    named = [f"{bullet}`{path}`" for path in paths[:cap]]
    if len(paths) > cap:
        named.append(closing.format(len(paths) - cap))
    return joiner.join(named)


def _drift_ack_reason(last_message: str) -> str | None:
    """Return the justification on `last_message`'s explicit `ACK: ...` marker, or None when it carries none.

    Takes the LAST match so a stray reference earlier in the message loses to the
    concluding line.
    """
    if not last_message:
        return None
    matches = list(_DRIFT_ACK_RE.finditer(last_message))
    if not matches:
        return None
    return matches[-1].group(1).strip() or None


def _parse_orchestrator_continue(comments: list) -> list:
    """Return the comments whose body contains an exact-line
    `/orchestrator continue` operator command."""
    return [
        comment
        for comment in comments
        if _ORCHESTRATOR_CONTINUE_RE.search(comment.body or "")
    ]


def _is_bare_orchestrator_continue(comment) -> bool:
    """True when the comment's ENTIRE body is the command line and nothing
    else -- a content-free nudge whose consumption drops no guidance."""
    return (
        _ORCHESTRATOR_CONTINUE_RE.fullmatch((comment.body or "").strip())
        is not None
    )


def _authorized_oversized_candidate(comment) -> str | None:
    """The commit an operator's whole-comment authorization names, or None.

    None is "this comment is not that command", and a line of it under a paragraph is
    not. What was written comes back, a commit or not, and a command with
    nothing after it answers with the empty string rather than None -- it is
    still a command, and one nobody could act on is owed the same answer a
    misspelled commit is.
    """
    written = (getattr(comment, "body", "") or "").strip()
    found = _AUTHORIZE_OVERSIZED_RE.fullmatch(written)
    if found is None:
        return None
    return (found.group("candidate") or "").strip()


def _continue_command_action(new_comments: list, park_reason) -> str:
    """Classify an operator `/orchestrator continue` on a park that carries no
    preserved feedback batch to replay.

    `new_comments` is the fresh trusted issue-thread comments since the last
    consumed watermark. Returns:

      * ``"retry"``       -- a retryable session-failure park
        (`_CONTINUE_PARK_REASONS`) whose fresh comments are ALL bare continues:
        retry the parked dev flow intentionally, without feeding the bare
        command to the dev as guidance.
      * ``"refuse"``      -- any other park whose fresh
        comments are ALL bare continues: the command carries no answer, so
        refuse and stay parked.
      * ``"passthrough"`` -- no continue command is present, or some comment is
        not a bare continue: the caller's normal resume / drift path handles
        the comments.
    """
    if not _parse_orchestrator_continue(new_comments):
        return "passthrough"
    if not all(
        _is_bare_orchestrator_continue(comment) for comment in new_comments
    ):
        return "passthrough"
    if park_reason in _CONTINUE_PARK_REASONS:
        return "retry"
    return "refuse"
