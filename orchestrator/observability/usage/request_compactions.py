# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many context compactions one invocation's request usage collection observed, and how much of it that covers.

The count is read off the collection's own `compaction` markers, never off anything a marker is not: each explicit
boundary the collector kept is one compaction, so the signals are the collectors' -- a Codex native session log's
`compacted` line among the invocation's own lines, and a Claude stream's `system` `compact_boundary` frame, a subagent's
included. What a collector never marks is never counted: an earlier invocation's lines a resume's log still holds, the
`ContextCompaction` item a Codex log repeats each compaction under, a boundary replayed under the identity an earlier
one gave (a Claude frame's `uuid`, whatever session it names, a Codex `compacted` line's `window_id`, an earlier
invocation's included), a boundary that could be repeating one the collector never kept (a Codex window let go to its
bound or opened on a line no reading could place, or an identity too long to keep), a reset, a model switch, and a
running sum that drops or holds still after a compaction.

The coverage says what the count is worth. `complete` is a count over the whole invocation, so a zero there is a
measured zero; `partial` is a lower bound -- the scan reached the invocation's own lines but its scope is `partial`,
which a gap the scan bounds record anywhere in its read makes it (`scan-limit`, `oversize-lines`, `correlation-limit`,
`native-read-interrupted`): a scan cut short, a line too long to read, an earlier invocation's included, and a
correlation bound that left every line readable -- a marker past the marker bound, a boundary that could be repeating
one never kept, or any other request or branch past its bound -- or a line or envelope of the invocation's own the
collector could not read could have been a marker. A metadata value refused for its length or shape alone
(`oversize-metadata`, `malformed-metadata`) leaves the scope, and so the count, whole; and
`unavailable` is no count at all -- the collection's status is `unavailable` (nothing attributable to the invocation
could be read, a stream printing no event at all included, or the collector failed), a scan was cut short before the
invocation's own lines, or the source marks no compaction, which an Antigravity stream never does. The count is taken
before any record's storage budget drops a marker, so a trajectory keeping fewer markers than were observed leaves it
whole.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from orchestrator.observability.usage import request_coverage as coverage, request_models

COMPACTION_COUNT = "compaction_count"
COMPACTION_COVERAGE = "compaction_coverage"

COMPLETE = "complete"
PARTIAL = "partial"
UNAVAILABLE = "unavailable"
COVERAGES = (COMPLETE, PARTIAL, UNAVAILABLE)

# The limitation a collection lists where its source never prints a compaction boundary.
NO_COMPACTION_MARKERS = "no-compaction-markers"


@dataclass(frozen=True)
class CompactionCount:
    """The compactions one invocation's collection observed, None where it establishes no count, and its coverage."""

    count: int | None
    coverage: str

    @classmethod
    def of(cls, request_usage: coverage.RequestUsage) -> CompactionCount:
        """The count `request_usage` establishes, judged on its coverage before any record drops a marker."""
        collected = request_usage.coverage
        if _uncountable(collected):
            return cls(None, UNAVAILABLE)
        count = sum(marker.kind == request_models.COMPACTION for marker in request_usage.markers)
        if collected.scan_scope == coverage.PARTIAL_SCOPE or _unread(collected):
            return cls(count, PARTIAL)
        return cls(count, COMPLETE)

    def to_dict(self) -> dict[str, Any]:
        """The two fields an `agent_exit` record carries, the count left out where there is none."""
        return request_models.compact({COMPACTION_COUNT: self.count, COMPACTION_COVERAGE: self.coverage})


def _uncountable(collected: coverage.CollectionCoverage) -> bool:
    """Whether a collection establishes no count: its source marks none, or it read nothing of the invocation.

    A collection whose status is `unavailable` attributed nothing to the invocation, a stream with no event in it
    included, and a scan cut short before the invocation's own lines read none of them.
    """
    if NO_COMPACTION_MARKERS in collected.limitations:
        return True
    if coverage.collection_status(collected.reasons, 0) == coverage.UNAVAILABLE:
        return True
    return collected.scan_scope == coverage.PARTIAL_SCOPE and not collected.reached_invocation


def _unread(collected: coverage.CollectionCoverage) -> bool:
    """Whether a line of the invocation's own went unread, so could have been a compaction boundary.

    A stream's malformed lines are all its own, while a native log's lines before the invocation's boundary leave none
    of its own unread; every collector counts a line whose envelope it could not read only where the line is the
    invocation's own.
    """
    own_lines = collected.own_malformed_lines
    if own_lines is None:
        own_lines = collected.reasons.get(coverage.MALFORMED_LINES, 0)
    return bool(own_lines or collected.reasons.get(coverage.MALFORMED_ENVELOPES, 0))
