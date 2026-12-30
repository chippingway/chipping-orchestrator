# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How much of the issue thread a developer prompt has been handed, apart from where a reply starts.

Delivery is recorded as one stretch of the thread: the
comments numbered above `delivered_after_comment_id`, through
`delivered_through_comment_id`. A record missing either counts
nothing as delivered: no reader may take a missing field as feedback somebody
answered. Which roads move each end, and why the stretch is kept apart from the
reply boundary `last_action_comment_id`, is in `docs/state-machine.md#pinned-state`
("Pinned state", under its in-review watermarks).

`known_through` and `known_through_both` bound what a watermark over the shared
IssueComment id space may cross.
"""
from __future__ import annotations

from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.comments import is_trusted_author
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    delivery_fields as _delivery_fields,
    delivery_records as _delivery_records,
    messages as _messages,
    run_grant_request as _run_grant_request,
)

# The newest issue-thread comment below the delivered stretch: one the excerpt
# of a prompt over the whole thread cut, or 0.
DELIVERED_AFTER = "delivered_after_comment_id"

# Where the delivered stretch ends: the newest issue-thread comment it holds, or
# where it starts if it holds none.
DELIVERED_THROUGH = _delivery_fields.PINNED_DELIVERED_THROUGH

# What the floor reads as where the prompt that set it left nothing out.
_FROM_THE_BEGINNING = 0

_THREAD = _delivery_fields.SURFACE_ISSUE_THREAD

# A road that quoted no reply whole vouches for none.
_NOTHING_QUOTED: frozenset = frozenset()


def _whole(recorded) -> int | None:
    """`recorded` where it is a comment id as its writers spell it, else None."""
    return recorded if _pinned_values.whole_number(recorded) else None


def _answered(seen, ours: set) -> bool:
    """Whether a comment the reply boundary crossed is nobody's unread input.

    A post of ours, by the ledger or the hidden marker; an author the
    allowlist does not trust, whose words no feedback reader ever hands
    anybody; or a bare operator control -- a whole-comment `/orchestrator
    continue`, `add-agent-runs`, or `authorize-oversized` -- which carries no
    words for a developer, so a road answering it spends nothing anybody is
    owed. Text on any line beside the command's is guidance, and is not
    answered here.
    """
    if seen.id in ours or not is_trusted_author(getattr(seen, "user", None)):
        return True
    if _comments._ORCH_COMMENT_MARKER in (getattr(seen, "body", None) or ""):
        return True
    return (
        _run_grant_request._is_bare_command(seen)
        or _messages._is_bare_orchestrator_continue(seen)
        or _messages._authorized_oversized_candidate(seen) is not None
    )


@dataclass(frozen=True)
class DeliveredThread:
    """The issue-thread comments a developer prompt has been handed: numbered above `after`, through `through`.

    Either one unrecorded covers nothing.
    """

    after: int | None
    through: int | None

    @classmethod
    def read(cls, state: PinnedState) -> DeliveredThread:
        """The delivered stretch `state` records."""
        after = _whole(state.get(DELIVERED_AFTER))
        return cls(after, _whole(state.get(DELIVERED_THROUGH)))

    def covers(self, comment_id: int) -> bool:
        """Whether the stretch holds the issue-thread comment `comment_id`: handed to a developer, or nobody's input."""
        if self.after is None or self.through is None:
            return False
        return self.after < comment_id <= self.through

    def joins(self, after: int, through: int) -> bool:
        """Whether the stretch above `after` through `through` meets or overlaps this one."""
        if self.after is None or self.through is None:
            return False
        return after <= self.through and self.after <= through

    def recorded(self) -> tuple:
        """Both ends: None where unrecorded, 0 for the thread's beginning, else a comment that existed when written."""
        return (self.after, self.through)

    @classmethod
    def quoted(cls, delivered: _delivery_records.PromptDeliverySnapshot) -> DeliveredThread:
        """The stretch `delivered`, a prompt over the WHOLE issue thread, quoted of it, before it joins a recorded one.

        The excerpt drops the oldest comments first, so what it left out is
        the run up to the newest comment it omitted, one cut part-way
        included, and everything after that reached the prompt or is nobody's
        input -- a post of ours, an outsider's comment the excerpt filtered.
        The stretch runs to the newest of those.
        """
        read = delivered.delivered_inputs(_THREAD) + delivered.filtering_decisions(_THREAD)
        omitted = [entry.id for entry in delivered.bounded_excerpt_omissions(_THREAD)]
        floor = max(omitted, default=_FROM_THE_BEGINNING)
        return cls(floor, max([floor, *(entry.id for entry in read)]))

    def reaches(
        self, boundary: int, gh: GitHubClient | None, issue: Issue | None, state: PinnedState,
        quoted: frozenset = _NOTHING_QUOTED,
    ) -> bool:
        """Whether nothing unread stands between this stretch and `boundary`.

        Answered without a read where the stretch already reaches it, and False
        where an end is unrecorded. Below it, the thread may hold comments some road crossed
        -- a park's own notice, or a thread an anchor or a park stamped over unread -- and
        with `gh` and `issue` the thread above the stretch is read to say
        which (without them, False): every comment up to `boundary` has to be nobody's input
        (`_answered`), or one of the `quoted` comments a prompt handed a developer whole.
        """
        if self.after is None or self.through is None:
            return False
        if self.through >= boundary:
            return True
        if gh is None or issue is None:
            return False
        ours = set(_comments._orchestrator_ids(state)) | quoted
        crossed = gh.comments_after(issue, self.through, state_comment_id=state.comment_id)
        return all(_answered(seen, ours) for seen in crossed if seen.id <= boundary)

    def carry(
        self, through: int | None, gh: GitHubClient, issue: Issue, state: PinnedState,
        quoted: frozenset = _NOTHING_QUOTED,
    ) -> None:
        """Carry this stretch in `state` to `through`, where nothing unread stands between.

        The rule is `reaches`'s: what stands above the stretch is read off the
        thread, the road's word taken for the `quoted` comments alone, so a reply
        a recovered notice was stamped over, or guidance a grant left owed,
        keeps the stretch below it while the boundary moves on.
        """
        if through is not None and self.reaches(through, gh, issue, state, quoted):
            state.set(DELIVERED_THROUGH, max(through, self.through))


def records_delivery(
    state: PinnedState, delivered: _delivery_records.PromptDeliverySnapshot | DeliveredThread,
) -> None:
    """Record what `delivered`, a prompt over the WHOLE issue thread, quoted of it.

    `delivered` is the prompt's record, or the stretch it quoted
    (`DeliveredThread.quoted`) where that was kept apart from the prompt.
    A thread with no human comment on it is recorded all the same, as the
    stretch over our own posts: a stretch left unrecorded there would count
    no reply a later resume hands over as delivered. The stretch joins the
    one recorded where the two meet, and otherwise replaces it: a gap between
    them is comments no prompt quoted, and one stretch cannot leave them out.
    """
    quoted = delivered if isinstance(delivered, DeliveredThread) else DeliveredThread.quoted(delivered)
    floor, through = quoted.recorded()
    prior = DeliveredThread.read(state)
    if prior.joins(floor, through):
        floor = min(floor, prior.after)
        through = max(through, prior.through)
    state.set(DELIVERED_AFTER, floor)
    state.set(DELIVERED_THROUGH, through)


def reads_through(state: PinnedState, through: int) -> None:
    """Move the reply boundary to `through` over posts of ours, carrying the delivered stretch with it.

    The caller vouches that `through` crosses only posts of ours; the thread is not
    read. The stretch follows only where it already reaches the boundary the walk
    began at: the boundary may stand over comments a road crossed with nobody handed
    them, and the stretch may not step over those to whatever comes after.
    """
    delivered = DeliveredThread.read(state)
    boundary = _whole(state.get(_pinned_keys.LAST_ACTION_COMMENT_ID))
    if boundary is not None and delivered.reaches(boundary, None, None, state):
        state.set(DELIVERED_THROUGH, max(through, delivered.through))
    state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, through)


def known_through(first_read: list, *recorded) -> int | None:
    """The newest id beneath which a snapshot's two reads missed no comment landing between them, or None.

    Why two reads of the shared id space need a bound is in the section the
    module links. What is certain is that every comment numbered at or below
    one that already existed when the first read began was there for both,
    though a read may leave some out (those quoting the pinned-state marker,
    say). Such an id is the newest comment `first_read` carries, and every id
    in `recorded` -- ids a record named before either read, such as the ledger
    of our own posts, the delivered stretch, a persisted watermark, or the
    frozen record of a prompt this tick built. Anything in `recorded` that is
    not a whole comment id names nothing.
    """
    known = [comment.id for comment in first_read]
    known.extend(found for found in map(_whole, recorded) if found is not None)
    return max(known, default=None)


def known_through_both(gh: GitHubClient, issue: Issue, thread: list, conversation: list, *recorded) -> int | None:
    """The bound of a snapshot that read the issue `thread` first and the pull request's `conversation` second.

    Where every comment the second read carries is under `known_through`'s own
    bound, that bound is the answer and nothing more is read. Where one is
    above it, the thread is read again past its first read's newest comment,
    behind the second read, and the bound rises to the newest id a batch or
    `recorded` carries -- but stays below the first comment that read finds,
    one that landed since the first read and is in neither batch. That read
    names no pinned comment, so a comment quoting the pinned-state marker is
    left out of it and holds nothing back. What becomes of a comment above the
    bound is for the scan that next reads it to say.
    """
    bound = known_through(thread, *recorded)
    if all(bound is not None and seen.id <= bound for seen in conversation):
        return bound
    newest = max((seen.id for seen in thread), default=None)
    landed = [seen.id for seen in gh.comments_after(issue, newest)]
    bound = known_through([*thread, *conversation], *recorded)
    return min(bound, min(landed) - 1) if landed else bound
