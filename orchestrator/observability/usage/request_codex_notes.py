# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a Codex native session log's lines mark beside the requests they report: the boundaries the invocation's lines
print, the context windows the log's `compacted` lines open, and the subagent threads the invocation's lines name.

None of it shares state with the branch history `request_codex_history` keeps. `request_codex_fold`'s pass hands it
each line that could mark a boundary or name a thread, and only the invocation's own lines become markers or the gaps
those markers and threads leave; a window any line names is still read through the shared metadata, so an earlier
invocation's `window_id` too long to keep, or no string, counts in its oversize or malformed gaps.

Markers. A `turn_context` naming another model than the last one its branch ran on is a `model-change` marker -- a
child turn's naming that turn and the one it was started from -- a `compacted` line a `compaction` marker, and a
`thread_rolled_back` event a `reset` marker. A compaction opens a context window of its own, so a `compacted` line of
the invocation's naming the `window_id` an earlier `compacted` line named -- an earlier invocation's included -- is that
compaction recorded again and marks nothing; one naming none cannot be shown to repeat another. The earlier
invocations' windows are remembered to the marker bound, the latest kept. Once one is let go, or a line no reading could
place went by -- one the scan left unread, or whose envelope nothing can be read off -- a window could have been opened
that none of the kept ones is, so a line of the invocation's naming a window none of them is could be repeating it: it
marks nothing and is a `correlation-limit` gap. So is one naming a window this collection refused, too long to keep or
no string, which could be repeating any. The invocation's own windows are remembered as they are marked.

Subagents. A subagent thread the invocation's lines name -- in an `item_completed` `SubAgentActivity`, or in a legacy
history's `sub_agent_activity` event -- has its requests in a log of that thread's own, which this pass never reads, so
it is usage this collection saw happen and could not observe: a gap rather than a silence.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from orchestrator.observability.usage import (
    request_codex_scope as native,
    request_coverage as coverage,
    request_models,
    request_scan,
)
from orchestrator.observability.usage.request_codex_turns import Turn

# The events marking a boundary, each by the marker it is.
EVENT_MARKERS = MappingProxyType({"thread_rolled_back": request_models.RESET})
_ITEM_COMPLETED = "item_completed"
# The events naming a subagent's activity, each by the type the activity it carries is spelled with.
_ACTIVITIES = MappingProxyType({_ITEM_COMPLETED: "SubAgentActivity", "sub_agent_activity": "sub_agent_activity"})


@dataclass
class Notes:
    """The boundaries the invocation's lines mark, the context windows the log's `compacted` lines opened, and the
    subagent threads the invocation's lines name whose logs are their own.

    `unseen` is whether a window could have been opened that `windows` does not hold: an earlier invocation's let go
    to hold it to the bound, or one on a line no reading could place.
    """

    session_id: str | None
    limits: request_scan.CollectionLimits
    metadata: request_scan.Metadata
    markers: list[request_models.RequestMarker] = field(default_factory=list)
    child_threads: set[str] = field(default_factory=set)
    windows: dict[str, None] = field(default_factory=dict)
    unseen: bool = False
    gaps: Counter[str] = field(default_factory=Counter)

    def mark(
        self,
        line: native.Line,
        kind: str,
        models: tuple[str, str] | None = None,
        turn: Turn | None = None,
    ) -> None:
        """Keep an explicit boundary the invocation's line printed, within the marker bound.

        `models` is the model a `model-change` moves to and the one it moves from, and `turn` the child turn whose
        branch it bounds, where it is not the thread's.
        """
        if not line.own:
            return
        if len(self.markers) >= self.limits.markers:
            self.gaps[coverage.CORRELATION_LIMIT] += 1
            return
        model, previous = models or (None, None)
        turn_id = None if turn is None else turn.turn_id
        parent = None if turn is None else turn.parent_turn_id
        self.markers.append(request_models.RequestMarker(
            kind=kind,
            position=line.position,
            conversation_id=self.session_id,
            model=model,
            previous_model=previous,
            turn_id=turn_id,
            parent_turn_id=parent,
            branch=request_models.LEAD_THREAD if parent is None else (turn_id,),
        ))

    def compacted(self, line: native.Line) -> None:
        """Mark a `compacted` line of the invocation's own, where it is proven to open a window no earlier line did.

        Every earlier invocation's line is read before the invocation's own, so its windows are remembered first, the
        latest `limits.markers` of them kept. Once one is let go, an own window none of the kept ones is could be that
        one again, so it proves no compaction: a `correlation-limit` gap, leaving the count a floor. The invocation's
        own windows are remembered once marked, so never more of them than the marker bound. A refused window is never
        remembered, since no window kept could be it.
        """
        window = self._window(line)
        if window in self.windows:
            return
        if line.own:
            self._own_compaction(line, window)
        elif window:
            self.windows[window] = None
            if len(self.windows) > self.limits.markers:
                self.windows.pop(next(iter(self.windows)))
                self.unseen = True

    def noted(self, line: native.Line, name: str, payload: dict[str, Any]) -> None:
        """Read an event that is neither a turn's boundary nor a request: a reset, or a subagent's activity."""
        marker = EVENT_MARKERS.get(name)
        if marker is not None:
            self.mark(line, marker)
        elif line.own and name in _ACTIVITIES:
            self._activity(name, payload)

    def lose_track(self) -> None:
        """Note a line no reading could place: a `compacted` line it could have been opened a window none kept is."""
        self.unseen = True

    def _own_compaction(self, line: native.Line, window: str | None) -> None:
        """Mark a `compacted` line of the invocation's own naming no kept window, unless one never kept could be it."""
        if window is not None and (self.unseen or window == request_scan.REFUSED):
            self.gaps[coverage.CORRELATION_LIMIT] += 1
            return
        kept = len(self.markers)
        self.mark(line, request_models.COMPACTION)
        if window and len(self.markers) > kept:
            self.windows[window] = None

    def _window(self, line: native.Line) -> str | None:
        """The context window a `compacted` line opened: None where it names none to tell a repeat by, and `REFUSED`
        where it names one no string or too long to keep.
        """
        payload = line.event.get(native.PAYLOAD)
        if not isinstance(payload, dict):
            return None
        named = payload.get("window_id")
        if named is None or named == "":
            return None
        return self.metadata.text(named) or request_scan.REFUSED

    def _activity(self, name: str, payload: dict[str, Any]) -> None:
        """Note a subagent thread the invocation's activity names: its requests are in a log of its own, never read.

        A paginated history names it in a completed `SubAgentActivity` item, and a legacy one also in a
        `sub_agent_activity` event, for every activity but completion.
        """
        activity = payload.get("item") if name == _ITEM_COMPLETED else payload
        spelled = _ACTIVITIES[name]
        if not isinstance(activity, dict) or activity.get(native.TYPE) != spelled:
            return
        thread = self.metadata.text(activity.get("agent_thread_id"))
        if thread is None:
            self.gaps[coverage.SUBAGENT_UNIDENTIFIED] += 1
        elif thread in self.child_threads or len(self.child_threads) < self.limits.branches:
            self.child_threads.add(thread)
        else:
            self.gaps[coverage.CORRELATION_LIMIT] += 1
