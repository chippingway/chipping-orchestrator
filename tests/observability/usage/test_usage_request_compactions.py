# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A compaction count read off one request usage collection: its explicit markers alone, and what its coverage is worth.

The Codex captures are read end to end where their native log is (`analytics/trajectories`); here each collector's
stream is read directly, so a marker the stream prints, one it leaves out, one it repeats, and a line no reading could
place are told apart without a sink or a log on disk.
"""

import itertools
import json
import unittest
from collections.abc import Iterable
from types import MappingProxyType
from unittest.mock import patch

from orchestrator.observability.usage import (
    request_codex as codex,
    request_compactions as compactions,
    request_coverage as coverage,
    request_models as models,
    request_scan,
    trajectory,
)
from orchestrator.settings import agent_backends
from tests.observability.usage import (
    usage_agy_stream_capture as agy_capture,
    usage_claude_request_branches as branches,
    usage_claude_request_streams as stream,
    usage_codex_native_capture as codex_capture,
)

_OUTPUT = 40
_LEAD_COMPACTION = branches.compact_boundary()
_SUBAGENT_COMPACTION = branches.compact_boundary(parent_tool_use_id=branches.CALL)
# A frame naming no discriminator, or one that is no string -- a null one, or a `system` frame's subtype, included --
# could have been a boundary, and so could a line cut short.
_BOUNDARY_SUBTYPE = MappingProxyType({"subtype": "compact_boundary"})
_SHAPELESS_FRAMES = (
    ("a frame no reading names", stream.line({stream.TYPE: 7, **_BOUNDARY_SUBTYPE})),
    ("a frame naming a null type", stream.line({stream.TYPE: None, **_BOUNDARY_SUBTYPE})),
    ("a frame naming no type", stream.line({**_BOUNDARY_SUBTYPE})),
    ("a system frame naming no readable subtype", stream.line({stream.TYPE: "system", "subtype": 7})),
    ("a system frame naming no subtype", stream.line({stream.TYPE: "system"})),
)
_CUT_LINE = '{"type": "system", "subtype": "compact_bo'
_FIRST = stream.message("msg_a", _OUTPUT)
_SWITCHED = stream.message("msg_b", _OUTPUT, model=stream.OTHER_MODEL)
_ONE_PARTIAL = compactions.CompactionCount(1, compactions.PARTIAL)
_ONE_WHOLE = compactions.CompactionCount(1, compactions.COMPLETE)
_TWO_WHOLE = compactions.CompactionCount(2, compactions.COMPLETE)
# A boundary naming the frame it is, and one of another frame: a replay of the first is the same compaction again.
_IDENTIFIED = branches.compact_boundary(uuid="9844efea-01a0-4dd2-a947-1721c25855a6", session_id=stream.SESSION)
_OTHER_IDENTIFIED = branches.compact_boundary(uuid="3f0c2d8e-5b7a-4c41-9d2e-8a6b1f0e7c55", session_id=stream.SESSION)
# The first boundary replayed leaving its session out: the process's own, as its `init` frame named it.
_SESSIONLESS = branches.compact_boundary(uuid="9844efea-01a0-4dd2-a947-1721c25855a6")
# An identity one longer than this collection keeps: a boundary naming it could be repeating any.
_REFUSED_ID = "x" * (request_scan.MAX_METADATA_CHARS + 1)
_REFUSED_IDENTITY = branches.compact_boundary(uuid=_REFUSED_ID, session_id=stream.SESSION)
_CLAUDE_CASES = (
    ("no boundary", _FIRST, compactions.CompactionCount(0, compactions.COMPLETE)),
    (
        "a lead and a subagent boundary, beside a model switch",
        (_LEAD_COMPACTION, *_FIRST, _SUBAGENT_COMPACTION, *_SWITCHED),
        compactions.CompactionCount(2, compactions.COMPLETE),
    ),
    *((name, (_LEAD_COMPACTION, frame), _ONE_PARTIAL) for name, frame in _SHAPELESS_FRAMES),
    ("a line cut short", (_LEAD_COMPACTION, _CUT_LINE), _ONE_PARTIAL),
    ("a boundary replayed under its uuid", (_IDENTIFIED, *_FIRST, _IDENTIFIED), _ONE_WHOLE),
    ("a boundary replayed leaving its session out", (_IDENTIFIED, *_FIRST, _SESSIONLESS), _ONE_WHOLE),
    ("two boundaries of their own", (_IDENTIFIED, *_FIRST, _OTHER_IDENTIFIED), _TWO_WHOLE),
)
# The switched resume's `compacted` line, and that line opening another context window: a log repeating the first
# records one compaction twice, while the second is a compaction of its own.
_CODEX_COMPACTED = next(line for line in codex_capture.log_lines() if '"type":"compacted"' in line)
_COMPACTED_EVENT = json.loads(_CODEX_COMPACTED)
_COMPACTED_PAYLOAD = _COMPACTED_EVENT["payload"]
_NEXT_WINDOW = json.dumps({
    **_COMPACTED_EVENT,
    "payload": {**_COMPACTED_PAYLOAD, "window_id": "01a1d011-0000-7000-8000-000000000001"},
})
_REFUSED_WINDOW = json.dumps({**_COMPACTED_EVENT, "payload": {**_COMPACTED_PAYLOAD, "window_id": _REFUSED_ID}})
_CODEX_CASES = (
    ("the line repeated", _CODEX_COMPACTED, _ONE_WHOLE),
    ("a line opening another window", _NEXT_WINDOW, _TWO_WHOLE),
)
# The last resume, its earlier invocations' lines holding one more `compacted` line, which opened another window.
_LAST_PAST_TWO_WINDOWS = codex_capture.LAST._replace(start=codex_capture.LAST.start + 1)
_ZERO_WHOLE = compactions.CompactionCount(0, compactions.COMPLETE)
_ZERO_PARTIAL = compactions.CompactionCount(0, compactions.PARTIAL)
_COMPACT = json.JSONEncoder(separators=(",", ":"))
# A line the scan could not read, by where it stands in the plain resume's log: one before the boundary is an earlier
# invocation's, so leaves the resume read whole, while one past it could have been a compaction of its own.
_UNREAD_LINES = (
    ("an earlier invocation's line", 2, _ZERO_WHOLE),
    ("the resume's own line", codex_capture.RESUMED.start + 2, _ZERO_PARTIAL),
)
# Collections no count is established for: a collector that failed, a stream with nothing in it, and a source that
# never marks a compaction.
_NO_COUNT = (
    ("a failed collector", coverage.RequestUsage.failed()),
    ("an empty stream", trajectory.parse_agent_request_usage(agent_backends.CLAUDE, "")),
    (
        "a stream printing no event",
        trajectory.parse_agent_request_usage(agent_backends.CLAUDE, 'Claude Code banner\n{"type": "rate_limit_event"}'),
    ),
    (
        "an Antigravity stream",
        trajectory.parse_agent_request_usage(agent_backends.AGY, "\n".join(agy_capture.FRESH_RUN)),
    ),
)
# A collection whose markers name every kind, the compactions among them, over the whole invocation.
_EVERY_KIND = coverage.RequestUsage(
    coverage.CollectionCoverage(MappingProxyType({}), scanned_lines=4),
    markers=(
        models.RequestMarker(models.RESET, 0),
        models.RequestMarker(models.COMPACTION, 1),
        models.RequestMarker(models.MODEL_CHANGE, 2, model=stream.OTHER_MODEL, previous_model=stream.MODEL),
        models.RequestMarker(models.COMPACTION, 3),
    ),
)
_MEASURED_ZERO = MappingProxyType({
    compactions.COMPACTION_COUNT: 0,
    compactions.COMPACTION_COVERAGE: compactions.COMPLETE,
})
_NO_FIELDS = MappingProxyType({compactions.COMPACTION_COVERAGE: compactions.UNAVAILABLE})


def _claude(*lines: str) -> compactions.CompactionCount:
    stdout = "\n".join((stream.init(), *lines, branches.terminal()))
    return compactions.CompactionCount.of(trajectory.parse_agent_request_usage(agent_backends.CLAUDE, stdout))


def _codex(run: codex_capture.Invocation, lines: list[str]) -> compactions.CompactionCount:
    """The count of `run`, its native log holding `lines`."""
    invocation = codex.Invocation(codex_capture.SESSION_ID, run.resumed, run.launched_at, run.start)
    collected = codex.collect(run.stdout, codex.NativeSession(invocation, enumerate(lines)))
    return compactions.CompactionCount.of(collected)


def _logged(run: codex_capture.Invocation) -> list[str]:
    return list(codex_capture.log_lines(run.end))


def _renumbered(*parts: Iterable[str]) -> list[str]:
    """The lines of `parts` in turn, each one's `ordinal` its place among them, written as compactly as the log's."""
    numbered = enumerate(map(json.loads, itertools.chain(*parts)))
    return [_COMPACT.encode({**event, "ordinal": ordinal}) for ordinal, event in numbered]


def _replayed(*earlier: str) -> list[str]:
    """The last resume's log, `earlier` written after the switched resume's `compacted` line, and that line written
    again among the last resume's own lines.
    """
    logged = _logged(codex_capture.LAST)
    at = logged.index(_CODEX_COMPACTED) + 1
    lines = _renumbered(logged[:at], earlier, logged[at:])
    last = json.loads(lines[-1])
    restamped = {**_COMPACTED_EVENT, "timestamp": last["timestamp"], "ordinal": len(lines)}
    return [*lines, json.dumps(restamped)]


class CompactionCountTest(unittest.TestCase):
    """Each explicit boundary is one compaction, and the coverage says whether a count is whole, a floor, or none."""

    def test_claude_boundaries_are_counted_once(self) -> None:
        for name, lines, expected in _CLAUDE_CASES:
            with self.subTest(name):
                self.assertEqual(_claude(*lines), expected)

    def test_codex_compactions_are_counted_once(self) -> None:
        # Each compaction opens a context window of its own, so the line naming the window an earlier one opened --
        # an earlier invocation's included -- is that compaction again.
        for name, beside, expected in _CODEX_CASES:
            with self.subTest(name):
                lines = _logged(codex_capture.SWITCHED)
                lines.insert(lines.index(_CODEX_COMPACTED) + 1, beside)
                self.assertEqual(_codex(codex_capture.SWITCHED, lines), expected)
        with self.subTest("a later resume repeating an earlier invocation's window"):
            self.assertEqual(_codex(codex_capture.LAST, _replayed()), _ZERO_WHOLE)

    def test_only_own_unread_lines_leave_a_floor(self) -> None:
        for name, position, expected in _UNREAD_LINES:
            with self.subTest(name):
                lines = _logged(codex_capture.RESUMED)
                lines[position] = "{"
                self.assertEqual(_codex(codex_capture.RESUMED, lines), expected)

    def test_only_compaction_markers_count(self) -> None:
        self.assertEqual(
            compactions.CompactionCount.of(_EVERY_KIND),
            compactions.CompactionCount(2, compactions.COMPLETE),
        )

    def test_no_count_is_unavailable(self) -> None:
        for name, request_usage in _NO_COUNT:
            with self.subTest(name):
                counted = compactions.CompactionCount.of(request_usage)
                self.assertEqual(counted, compactions.CompactionCount(None, compactions.UNAVAILABLE))
                self.assertEqual(counted.to_dict(), _NO_FIELDS)

    def test_a_measured_zero_is_written(self) -> None:
        self.assertEqual(_claude(*_FIRST).to_dict(), _MEASURED_ZERO)


class UnprovenCompactionTest(unittest.TestCase):
    """A boundary that could be repeating one the collection never kept adds nothing, and leaves the count a floor."""

    def test_a_marker_bound_leaves_a_floor(self) -> None:
        with patch.object(request_scan, "MAX_MARKERS", 1):
            counted = _claude(_LEAD_COMPACTION, *_FIRST, _SUBAGENT_COMPACTION)
        self.assertEqual(counted, _ONE_PARTIAL)

    def test_a_window_never_kept_proves_no_compaction(self) -> None:
        # The last resume names the switched resume's window again, which the collection never kept.
        with self.subTest("let go"), patch.object(request_scan, "MAX_MARKERS", 1):
            # The earlier invocations opened more windows than the bound remembers, so the first was let go.
            self.assertEqual(_codex(_LAST_PAST_TWO_WINDOWS, _replayed(_NEXT_WINDOW)), _ZERO_PARTIAL)
        with self.subTest("on a line too long to read"):
            lines = _replayed()
            lines[lines.index(_CODEX_COMPACTED)] = _CODEX_COMPACTED.ljust(request_scan.MAX_LINE_CHARS + 1)
            self.assertEqual(_codex(codex_capture.LAST, lines), _ZERO_PARTIAL)

    def test_a_refused_identity_proves_no_compaction(self) -> None:
        # Every copy of a boundary naming an identity too long to keep is unproven; a boundary beside them still counts.
        with self.subTest("a Claude boundary"):
            self.assertEqual(_claude(_IDENTIFIED, _REFUSED_IDENTITY, *_FIRST, _REFUSED_IDENTITY), _ONE_PARTIAL)
        with self.subTest("a Codex window"):
            lines = _logged(codex_capture.SWITCHED)
            lines[lines.index(_CODEX_COMPACTED)] = _REFUSED_WINDOW
            lines.insert(lines.index(_REFUSED_WINDOW), _REFUSED_WINDOW)
            self.assertEqual(_codex(codex_capture.SWITCHED, lines), _ZERO_PARTIAL)


if __name__ == "__main__":
    unittest.main()
