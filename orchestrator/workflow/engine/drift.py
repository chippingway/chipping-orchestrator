# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Detect requirement changes against the recorded baseline.

The content_hash owner defines which text is human guidance. This owner persists
the first baseline, compares a reading against it, and builds the prompt that
resumes implementation with the changed text. What pre-implementation drift
resets belongs to the decomposition stage (`stages/decomposition/drift.py`),
and so does the notice it posts (`stages/decomposition/ready_notice.py`). A
recorded baseline is compared with the current fingerprint and nothing else:
one it does not reproduce is the drift it reads as, whoever wrote it, and
nothing here rewrites it.

An issue whose workflow label reads `workflow:blocked` is answered with
nothing done. It is waiting on prerequisites, and what it says is compared
when it legitimately enters `workflow:ready`, before anything implements --
so nothing here hashes its thread, records or initializes a baseline on it,
or reports drift a route could act on: an edit made while it waits is still
there to compare, against a baseline nothing replaced, once the hold is
released.

It also says what a missing baseline means. Every check but one takes the first
reading it meets as the baseline -- or the observed reading a stage recorded in
its place -- and persists it. The one is `ready`'s, on a split's child
(`stages/decomposition/ready.py`): a child is created carrying the requirements
its split cut for it, so a child whose record carries neither reading
(`content_hash.unbaselined`) has nothing proving it still says what it was created saying,
and is routed to decomposition rather than given its current content as an
unchanged baseline. That decision consumes exactly the thread it compared, so
it hands the check its own reading, and lands the baseline in the checkpoint
its handoff writes rather than in a write of the check's.

What a resume consumes is decided by one frozen read, which `drift_delivery.py`
beside this owner freezes with the prompt built from it -- on an open pull
request as much as before one, over that road's second surface as well. No road
here reads a thread's TIP: a tip crosses the context a bounded excerpt dropped,
a reply written while the agent was out, and a run no developer ever read the
prompt through. A reroute that invokes nobody at all -- the `documenting`
unwind -- records the requirements revision for itself and nothing about the
conversation, since a label change delivers no words."""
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
    """Return the new hash if the user-visible content drifted since the
    prior stored value, or None when unchanged.

    An issue whose workflow label reads `workflow:blocked` answers None with
    nothing hashed, staged, or written: its requirements wait for its release
    to `workflow:ready`, whose decision compares them against the baseline
    left exactly as it stood.

    On the FIRST call for an issue (no prior hash in pinned state), persist
    the current value via `gh.write_pinned_state` immediately -- unless a
    stage recorded the reading it acted on as `observed_user_content_hash`,
    which then stands in for the missing baseline: the current value is
    persisted only where it still matches, and anything written after that
    reading is reported as the drift it is. Doing it in-memory only would lose
    the baseline whenever the calling handler's early-return path
    (awaiting-human-with-no-new-comments, debounce, …) skips its own state
    write; the very next edit would then be classified as the new baseline and
    silently absorbed. The cost is one extra write on an issue's first
    encounter; in steady state the hash is already set and this branch never
    fires.

    A recorded baseline -- or the observed reading standing in for one -- is
    held to the one current fingerprint. A value no current reading of the
    thread reproduces, whatever producer wrote it, is reported as drift and
    left as recorded: the route that answers the drift is what records the
    next one, so nothing on the thread is folded into a baseline nobody read
    it against.

    `answered` is what a park waiting on a human had already read -- the
    frozen comments at or below its watermark. Replies past that watermark
    are answers to the park, and the frozen reply batch is what delivers,
    filters, and settles them; counted as an edit here they would take the
    drift road instead, which quotes them inside a conversation excerpt of
    its own and settles them under a record the park's own resume never made
    -- the command the batch reserves and the marker it refuses included. So
    on a parked tick only a change the replies do not explain -- the title,
    the body, a comment the park had already read -- is drift.

    `reading` is a read of the thread the caller already holds and decides
    more on -- the `ready` decision, which consumes exactly the comments it
    compared, and a parked decomposition, whose resume delivers the replies
    of the same read. The fingerprint is taken off it, and a first baseline, or one
    the observed reading confirmed, is staged on `state` and written by
    nobody here: the caller's own checkpoint lands it, and a caller that never
    reaches that checkpoint licenses nothing on it either.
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
    """Compare a frozen revision to the recorded baseline, initializing the first reading when allowed."""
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

    Used by handlers that detect a user content drift mid-implementation:
    the dev session is locked to whichever backend wrote `dev_session_id`,
    so we cannot re-decompose, but we CAN feed the new context to the
    existing session and let it commit any additional work. Including the
    comments thread matters because the hash also drifts when the human
    adds acceptance criteria as a NEW comment (not just a body edit), and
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
