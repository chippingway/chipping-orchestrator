# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Issue and pull-request comments stamped and tracked as orchestrator output.

The hidden marker survives eviction from the bounded id ledger. Both identify
our comments without treating a shared token account as exclusively automated.
A developer report carries the marker in its own rendering and enters the
ledger on whichever reading finds it on the thread (`report_publishing`); a
verification artifact does the same through `verification_comments`, which
records into this one. Callers persist the modified ledger; prompt_context owns
trusted thread reads.

Whether a notice is already said (`said_under`) is asked here too, the
question a notice posted once puts to its thread before posting: a comment of
ours carrying the notice's marker, found through the delivery-receipt owner
(`delivery_receipts`) on the client's own login."""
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
    """Set of comment ids the orchestrator itself posted on this issue/PR.
    Used to filter the orchestrator's own messages out of "new feedback"
    scans without falling back to author-login matching -- a PAT shared
    with a human reviewer's GitHub account would otherwise have its real
    review comments swallowed as bot noise (and the PR pinged ready for
    human merge over them).
    """
    raw = state.get(_ORCH_COMMENT_IDS) or []
    return {int(comment_id) for comment_id in raw}


def _track_orchestrator_comment(state: PinnedState, *comment_ids: int) -> None:
    """Record that this orchestrator posted each of `comment_ids`, once each.

    Idempotent, because the ledger is a SET of ids kept in a bounded list and
    a second entry for one comment buys nothing while costing a slot. Callers
    layer -- a road that posts through a wrapped client and then through
    `_post_issue_comment` records the same id twice -- so an id already here
    keeps the position it has: what the bound evicts is the oldest comment
    rather than the least recently re-recorded. GitHub numbers comments in one
    ascending space, so the oldest are the smallest ids, wherever each landed
    in the list.

    Several at once is a road merging what another reading of the comment
    recorded (`review_comment._Reread.lays_over`): every road adds to the ledger,
    so an id either side recorded is kept as long as it is among the newest
    the bound holds, appended in the order given behind the ones already here.
    An id one side's own post already evicted is offered back that way, and is
    evicted again rather than a newer one in its place.

    The bound holds on every call, whether or not it adds an id: a ledger
    already past it -- one an older binary or a hand edit left -- is cut to the
    newest it holds, so a merge that brings nothing new still leaves a bounded
    ledger for the write behind it. It counts comments rather than entries: an
    id a ledger carries twice is held once, where it first stands, before
    anything is cut, so no comment goes that the bound has room for.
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
    recording a comment that has. Publishing a report records the comment it
    landed as, so a measurement taken before that publication has to carry the
    entry it will add.

    The writer above is idempotent, which is right for it and wrong here: an id
    the ledger already holds reserves nothing at all, and the measurement then
    under-counts by exactly the entry the real publication goes on to add. So
    the id reserved is one this ledger does NOT hold.

    `widest` is the width the caller's domain records an id at, and the search
    walks DOWN from it. A real comment id is never wider, so the entry reserved
    is never narrower than the one that lands; and the walk is bounded by the
    entries this ledger carries, which the cap above bounds in turn, so it
    stays at that width and ends within a step per entry.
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
    """Append the hidden orchestrator-comment marker to `body` (idempotent).

    Every orchestrator-posted comment carries this marker so the
    user-content hash can identify bot comments even after their id has
    been evicted from the bounded `orchestrator_comment_ids` cap. The
    marker is an HTML comment, invisible in rendered Markdown.
    """
    if _ORCH_COMMENT_MARKER in body:
        return body
    return f"{body}\n\n{_ORCH_COMMENT_MARKER}"


def _post_issue_comment(
    gh: GitHubClient, issue: Issue, state: PinnedState, body: str,
):
    """Post an issue comment AND record its id in pinned state so future
    `_handle_in_review` ticks recognize it as orchestrator-authored even when
    the PAT login is shared with a human reviewer. Caller is still responsible
    for `gh.write_pinned_state` -- this only mutates the in-memory state.

    The body is augmented with `_ORCH_COMMENT_MARKER` so the user-content
    hash can identify bot comments by marker (id-cap-resistant) in
    addition to by id (works for tracked-and-not-yet-evicted comments).
    """
    issue_comment = gh.comment(issue, _with_orch_marker(body))
    cid = getattr(issue_comment, "id", None)
    if cid is not None:
        _track_orchestrator_comment(state, int(cid))
    return issue_comment


def _post_pr_comment(
    gh: GitHubClient, pr_number: int, state: PinnedState, body: str,
):
    """PR-conversation comment counterpart to `_post_issue_comment`. Both
    surfaces share the IssueComment id namespace, so a single id list covers
    them. Inline review comments and PR review summaries live in different id
    spaces but the orchestrator never posts to those, so they need no entry.

    The body is augmented with `_ORCH_COMMENT_MARKER` for the same reason
    as `_post_issue_comment`: the user-content hash needs to identify
    bot comments even after their id has been evicted from the bounded
    `orchestrator_comment_ids` cap. PR-conversation comments do not feed
    into `_compute_user_content_hash` directly (the hash reads
    `issue.get_comments()`, not the PR's), but marker symmetry across
    surfaces keeps the filter rules uniform and avoids accidental
    inconsistency when a future tweak does start reading PR comments.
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
    """The comment of ours on `issue`'s thread already carrying `marker`; None where none does.

    "Have we already said this", asked by a notice that must reach its thread
    once before it is posted. Ours is both halves of the receipt
    (`delivery_receipts.carrying`): the marker, which its caller scopes to the
    one episode the notice belongs to, and this client's login, since an HTML
    comment is plain text anybody may paste, and read from anybody it would
    silence a sentence a human is owed. The comment rather than the fact of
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
