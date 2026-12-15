# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How a run's context input moved: request by request along each branch, and over its lead thread.

A request's context input is everything its provider reports it read, normalized alike on every profile as
`context_input_tokens`, so the inputs of two requests say how much the context a branch carries moved between them:
the output and tool results the earlier one led to, any new prompt, and whatever a compaction or reset dropped,
never split among them. Each request is compared with the one before it on its own branch -- the one a `branch_order`
earlier -- so a subagent's requests are never compared with the lead thread's however the stream interleaves them,
and the first request of a branch is its opening, compared with nothing: no zero start is assumed. A request on no
established branch -- one whose stream leaves whose it is unknown -- is compared with none, and so is one whose frames
named two branches, which holds its place in the order of the one it kept but may be the other's, so the request after
it there has nothing before it to compare with either. A
resumed run's opening can hold the context it reloaded, what it was resumed with, or both -- a resume may compact
before its new message is sent -- and nothing here tells which.

Two requests are comparable only where both observed their context input -- an output-only observation never does --
and both are the same established kind of request on the same established model, a source naming no kind for any
request having one kind alone, a kind or model a request's frames named two of established as neither, and naming no
two agents between them; any other pair stays unknown, under the first reason in that order it fails on. A
change is `measured` where both are final and `provisional` where either is. The explicit boundaries the stream
printed on the branch since the earlier request -- before the opening, for an opening -- are counted beside it by kind,
so a change across a compaction, a reset, or a model change says so; none is inferred.

The lead thread's summary compares its first and last observed requests the same way, counting the boundaries
between them; a request naming a session its process's cannot be is another session's, so never either of them. It is
read over every request the collection observed, whatever a record keeps of them, and like each change it is no more
whole than the coverage beside it: a request the collection did not observe may lie between two it did. Nothing here
reads a cumulative total, a checkpoint, or another run's usage: a resumed run's opening is compared with the run before
it by a reader joining their records on the session, never here.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from operator import attrgetter
from typing import Any

from orchestrator.observability.usage import request_normalization as normalization
from orchestrator.observability.usage.request_models import (
    LEAD_THREAD,
    OUTPUT_SCOPE,
    PROVISIONAL,
    BranchKey,
    RequestMarker,
    RequestObservation,
    compact,
)

OPENING = "opening"
MEASURED = "measured"
UNKNOWN = "unknown"

# Why a request is compared with none: its branch is not established. Why two requests are not comparable, in the
# order a pair is judged: either's frames named two subagents or the two named two agents, either observed its output
# alone, either established no context input, either's source names kinds and named none or two for it, the two are
# different kinds of request, either ran on no established model -- or its frames named two -- or the two ran on
# different models.
BRANCH_UNESTABLISHED = "branch-unestablished"
OUTPUT_ONLY = "output-only"
INPUT_UNKNOWN = "input-unknown"
KIND_UNESTABLISHED = "kind-unestablished"
KIND_CHANGED = "kind-changed"
MODEL_UNESTABLISHED = "model-unestablished"
MODEL_CHANGED = "model-changed"
# Why the lead thread's summary compares nothing: it holds one request, or none is established as its.
SINGLE_REQUEST = "single-request"
NO_LEAD_REQUESTS = "no-lead-requests"

CONTEXT_CHANGE = "context_change"
LEAD_REQUESTS = "lead_requests"
CHANGE = "change"
_POSITION = attrgetter("position")


@dataclass(frozen=True)
class ContextChange:
    """How one request's context input moved from an earlier one's, and the boundaries the stream printed between.

    `tokens` is the signed difference, where the two are comparable; `reason` why they are not, where they are not.
    """

    state: str
    tokens: int | None = None
    reason: str | None = None
    boundaries: Mapping[str, int] = field(default_factory=dict)

    @classmethod
    def compared(cls, earlier: RequestObservation, later: RequestObservation) -> ContextChange:
        """How `later`'s context input moved from `earlier`'s, where the two are comparable at all."""
        reason = _incomparable(earlier, later)
        if reason is not None:
            return cls(UNKNOWN, reason=reason)
        settled = PROVISIONAL not in {earlier.status, later.status}
        tokens = (_input(later) or 0) - (_input(earlier) or 0)
        return cls(MEASURED if settled else PROVISIONAL, tokens)

    def to_dict(self) -> dict[str, Any]:
        return compact({
            "state": self.state,
            "tokens": self.tokens,
            "reason": self.reason,
            "boundaries": dict(self.boundaries) or None,
        })


@dataclass(frozen=True)
class Boundaries:
    """One collection's markers by the branch each bounds, every branch's in position order."""

    by_branch: Mapping[BranchKey, tuple[RequestMarker, ...]]

    @classmethod
    def of(cls, markers: Iterable[RequestMarker]) -> Boundaries:
        """The markers grouped by branch, a marker on no established branch counted on none."""
        grouped: defaultdict[BranchKey, list[RequestMarker]] = defaultdict(list)
        for marker in sorted(markers, key=_POSITION):
            if marker.branch is not None:
                grouped[marker.branch].append(marker)
        return cls({branch: tuple(kept) for branch, kept in grouped.items()})

    def between(
        self,
        branch: BranchKey,
        after: int | None,
        through: int,
        pair: tuple[RequestObservation, ...] = (),
    ) -> dict[str, int]:
        """How many markers of each kind `branch` holds past line `after` -- from its start, where that is None --
        through line `through`, counting only those that can bound each of `pair` (`RequestMarker.bounds`)."""
        kept = self.by_branch.get(branch, ())
        start = 0 if after is None else bisect_right(kept, after, key=_POSITION)
        end = bisect_right(kept, through, key=_POSITION)
        bounding = [
            marker.kind
            for marker in kept[start:end]
            if all(marker.bounds(side) for side in pair)
        ]
        return dict(Counter(bounding))

    def change(self, earlier: RequestObservation | None, later: RequestObservation) -> ContextChange:
        """How `later` moved from `earlier`, the request before it on its branch -- an opening, where none is.

        A request on no established branch, or whose frames named two, has no request before it to compare with, nor
        an opening of its own; nor is any boundary between them counted on a request `earlier` shares no branch with,
        its agent perhaps another one.
        """
        apart = earlier is not None and not earlier.shares_branch(later)
        if apart or not later.branch_established:
            return ContextChange(UNKNOWN, reason=BRANCH_UNESTABLISHED)
        after = None if earlier is None else earlier.position
        # A boundary read from another agent's request bounds neither request.
        pair = (later,) if earlier is None else (earlier, later)
        crossed = self.between(later.branch, after, later.position, pair)
        if earlier is None:
            return ContextChange(OPENING, boundaries=crossed)
        return replace(ContextChange.compared(earlier, later), boundaries=crossed)


def _input(observation: RequestObservation) -> int | None:
    return observation.usage.count(normalization.CONTEXT_INPUT_TOKENS)


def _incomparable(earlier: RequestObservation, later: RequestObservation) -> str | None:
    """The first reason the two requests' context inputs cannot be compared, or None where they can."""
    pair = (earlier, later)
    judged = (
        (BRANCH_UNESTABLISHED, not earlier.shares_branch(later)),
        (OUTPUT_ONLY, any(side.scope == OUTPUT_SCOPE for side in pair)),
        (INPUT_UNKNOWN, any(_input(side) is None for side in pair)),
        (KIND_UNESTABLISHED, not all(side.kind_established for side in pair)),
        (KIND_CHANGED, earlier.source_kind != later.source_kind),
        (MODEL_UNESTABLISHED, not all(side.model_established for side in pair)),
        (MODEL_CHANGED, earlier.attribution.model != later.attribution.model),
    )
    return next((reason for reason, failed in judged if failed), None)


def changes(
    observations: Iterable[RequestObservation],
    markers: Iterable[RequestMarker],
) -> tuple[ContextChange, ...]:
    """Each observation's change from the one before it on its own branch, in the order the observations are held."""
    boundaries = Boundaries.of(markers)
    previous: dict[BranchKey | None, RequestObservation] = {}
    kept: list[ContextChange] = []
    for observation in observations:
        kept.append(boundaries.change(previous.get(observation.branch), observation))
        previous[observation.branch] = observation
    return tuple(kept)


def _endpoint(observation: RequestObservation) -> dict[str, Any]:
    """What the lead thread's summary names of its first or last request: enough to compare it with another run's.

    A kind or model its frames named two of is established as neither, so it is left out. Its session is named where
    its collector keeps one for it -- a Claude or Codex request's -- so a reader joining records on the session sees a
    record's request of another session than the one the record names; an Antigravity step names none, its
    conversation leading a `conversation-step` `id`.
    """
    return compact({
        "id": observation.identity.key,
        "session_id": observation.identity.session_id,
        "source_kind": observation.source_kind if observation.kind_established else None,
        "model": observation.attribution.model if observation.model_established else None,
        "status": observation.status,
        normalization.CONTEXT_INPUT_TOKENS: _input(observation),
    })


def lead_summary(
    observations: Sequence[RequestObservation],
    markers: Iterable[RequestMarker],
) -> dict[str, Any] | None:
    """The lead thread's first and last observed requests and how its context input moved between them.

    None where the collection observed no request at all; one none of whose requests is established as the lead
    thread's -- each a subagent's, on no established branch, or in a session its process's cannot be -- says so. A
    request on no established branch, such as one whose frames named two sessions, is neither endpoint nor counted,
    since it may be no lead request at all, nor is one whose frames named a session other than its process's, which is
    no request of this process's lead thread.
    """
    if not observations:
        return None
    lead = [
        observation
        for observation in observations
        if observation.branch == LEAD_THREAD and observation.branch_established and observation.own_session
    ]
    if not lead:
        return {LEAD_REQUESTS: 0, CHANGE: ContextChange(UNKNOWN, reason=NO_LEAD_REQUESTS).to_dict()}
    first, last = lead[0], lead[-1]
    if first is last:
        change = ContextChange(UNKNOWN, reason=SINGLE_REQUEST)
    else:
        # Compared as two requests of one branch are, so the boundaries between them count only where they could.
        change = Boundaries.of(markers).change(first, last)
    return {
        LEAD_REQUESTS: len(lead),
        "first": _endpoint(first),
        "last": _endpoint(last),
        CHANGE: change.to_dict(),
    }
