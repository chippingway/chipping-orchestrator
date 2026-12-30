# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Issue and pull-request comments stamped and tracked as orchestrator output.

The hidden marker survives eviction from the bounded id ledger. What each of
the two may be trusted to say is in
`docs/security.md#comment-trust-boundary-allowed_issue_authors` ("Comment
trust boundary"). Callers persist the modified ledger."""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from github.Issue import Issue
from github.PullRequest import PullRequest

from orchestrator.github import comments as _trust
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.engine import delivery_receipts as _receipts

_ORCH_COMMENT_ID_CAP = 500

# The pinned field the comment-id ledger lives in. Named because a caller
# measuring a write it has not made yet has to see what this ledger already
# holds, and a second spelling of the field is a reservation that could be
# reading a different one.
_ORCH_COMMENT_IDS = "orchestrator_comment_ids"

_ORCH_COMMENT_MARKER = _trust.ORCHESTRATOR_COMMENT_MARKER


def _orchestrator_ids(state: PinnedState) -> set[int]:
    """The comment ids the ledger records as the orchestrator's own.

    The ledger tells ours by id and not by author login -- a PAT shared
    with a human reviewer's GitHub account would otherwise have its real
    review comments swallowed as bot noise.
    """
    raw = state.get(_ORCH_COMMENT_IDS) or []
    return {int(comment_id) for comment_id in raw}


def _track_orchestrator_comment(state: PinnedState, *comment_ids: int) -> None:
    """Record that this orchestrator posted each of `comment_ids`, once each.

    Idempotent, because the ledger is a SET of ids kept in a bounded list and
    a second entry for one comment buys nothing while costing a slot. New ids
    are appended in the order given, and an id already here
    keeps the position it has: what the bound evicts is the oldest comment
    rather than the least recently re-recorded. GitHub numbers comments in one
    ascending space, so the oldest are the smallest ids, wherever each landed
    in the list.

    The bound holds on every call, whether or not it adds an id: a ledger
    already past it is cut to the newest it holds, so a merge that brings
    nothing new still leaves a bounded ledger for the write behind it. It
    counts comments rather than entries: an id a ledger carries twice is held
    once, where it first stands, before anything is cut, so no comment goes
    that the bound has room for.
    """
    raw = state.get(_ORCH_COMMENT_IDS)
    entries = raw if isinstance(raw, list) else []
    # Each comment id once, where it first stands, keyed by the id. An entry
    # naming no comment -- a hand edit -- keys only itself, so it is neither
    # merged into an id it compares equal to nor taken for one.
    held = {
        (entry if _pinned_values.whole_number(entry) else object()): entry
        for entry in entries
    }
    held.update(
        (identified, identified)
        for identified in dict.fromkeys(map(int, comment_ids))
        if identified not in held
    )
    if list(held.values()) == entries and len(entries) <= _ORCH_COMMENT_ID_CAP:
        return
    # Whatever the bound leaves out goes, oldest first by id; an entry that
    # names no comment goes before any that does. Cut by key, so exactly the
    # entries past the bound go, whatever else compares equal to them.
    newest = set(sorted(
        held, key=lambda key: key if isinstance(key, int) else -1, reverse=True,
    )[:_ORCH_COMMENT_ID_CAP])
    state.set(_ORCH_COMMENT_IDS, [
        held[key] for key in held if key in newest
    ])


def _reserve_comment_slot(state: PinnedState, widest: int) -> None:
    """Reserve what recording one more comment will cost this ledger.

    For a caller MEASURING a write that has not happened yet, rather than one
    recording a comment that has.

    The writer above is idempotent, which is right for it and wrong here: an id
    the ledger already holds reserves nothing at all, and the measurement then
    under-counts by exactly the entry the real publication goes on to add. So
    the id reserved is one this ledger does NOT hold.

    `widest` is the largest id the caller's domain records, and the search
    walks DOWN from it, a step per entry held at most, so the entry reserved is
    as wide as any a real comment id adds.
    """
    raw = state.get(_ORCH_COMMENT_IDS)
    held = {
        entry for entry in raw if isinstance(entry, int)
    } if isinstance(raw, list) else set()
    reserved = widest
    while reserved in held:
        reserved -= 1
    _track_orchestrator_comment(state, reserved)


def _with_orch_marker(body: str) -> str:
    """`body` with the hidden orchestrator-comment marker appended, unless it already carries it."""
    if _ORCH_COMMENT_MARKER in body:
        return body
    return f"{body}\n\n{_ORCH_COMMENT_MARKER}"


def _post_issue_comment(
    gh: GitHubClient, issue: Issue, state: PinnedState, body: str,
):
    """Post `body` on the issue under the hidden marker, and return the comment.

    Its id is recorded in the ledger where the post came back with one; a post
    answered without an id goes unrecorded, with only the marker to tell it for
    ours. Caller is still responsible for `gh.write_pinned_state` -- this only
    mutates the in-memory state.
    """
    issue_comment = gh.comment(issue, _with_orch_marker(body))
    cid = getattr(issue_comment, "id", None)
    if cid is not None:
        _track_orchestrator_comment(state, int(cid))
    return issue_comment


def _post_pr_comment(
    gh: GitHubClient, pr_number: int, state: PinnedState, body: str,
):
    """PR-conversation comment counterpart to `_post_issue_comment`, a post
    answered without an id included. Both surfaces share the IssueComment id
    namespace, so a single id list covers them. Inline review comments and PR
    review summaries live in different id spaces but the orchestrator never
    posts to those, so they need no entry.
    """
    pr_comment = gh.pr_comment(pr_number, _with_orch_marker(body))
    cid = getattr(pr_comment, "id", None)
    if cid is not None:
        _track_orchestrator_comment(state, int(cid))
    return pr_comment


def said_under(
    gh: GitHubClient,
    issue: Issue | PullRequest,
    marker: str,
    *,
    thread: Iterable[Any] | None = None,
) -> Any | None:
    """The first comment of ours on `issue`'s thread carrying `marker`; None where none does.

    Ours is `delivery_receipts.carrying`'s answer, and the caller scopes the marker to
    the one episode its notice belongs to. The comment rather than the fact of
    it, because a caller adopting a notice already posted owes the ledger its
    id.

    The thread is the issue's conversation walked whole (`comments_after`
    from no watermark), since no watermark is sure to stand below a notice: a
    post can move its stage's watermarks past itself, and a poll posts without
    moving any, so a walk bounded by one could start above the very comment it
    looks for. `thread` is a reading the caller holds in place of that one --
    the raw thread, every comment beside the pinned record told by id, or a
    pull request's conversation, which is how a pull request is asked -- and
    is read no further than the first match.
    """
    read = gh.comments_after(issue, None) if thread is None else thread
    return next(_receipts.carrying(gh, read, marker), None)
