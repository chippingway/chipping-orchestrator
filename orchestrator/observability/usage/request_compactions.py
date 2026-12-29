# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many context compactions one invocation's request usage collection observed, and the coverage it states.

The count is of the collection's own `compaction` markers, taken before any record's storage budget drops one. Its
coverage says what it is worth: `complete` counts the whole invocation, so a zero there is measured, `partial` is a
lower bound, and `unavailable` is no count at all. What each collector marks, and what leaves a count short of
complete, is in the "Compaction counts" paragraph behind
`docs/observability.md#usage-parser-orchestratorobservabilityusage`.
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
    """Whether a collection establishes no count: its source marks none, or it established nothing of the invocation."""
    if NO_COMPACTION_MARKERS in collected.limitations:
        return True
    if coverage.collection_status(collected.reasons, 0) == coverage.UNAVAILABLE:
        return True
    return collected.scan_scope == coverage.PARTIAL_SCOPE and not collected.reached_invocation


def _unread(collected: coverage.CollectionCoverage) -> bool:
    """Whether a line of the invocation's own went unread, so could have been a compaction boundary.

    A `malformed-envelopes` gap is only ever the invocation's own line, while a `malformed-lines` one in a native log
    can be an earlier invocation's.
    """
    own_lines = collected.own_malformed_lines
    if own_lines is None:
        own_lines = collected.reasons.get(coverage.MALFORMED_LINES, 0)
    return bool(own_lines or collected.reasons.get(coverage.MALFORMED_ENVELOPES, 0))
