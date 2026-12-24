# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The compaction count an `agent_exit` record carries, and the one request usage collection it is read off.

The collection is the opt-in trajectory sink's: one per exit, made before either record is written, so the baseline
record states the count read off it whole and the trajectory record carries it. With that sink off nothing is collected
and the record states no count; a collection or a reading that fails costs neither record more than the count.
"""

import tempfile
from pathlib import Path
from unittest.mock import patch

from orchestrator.observability.analytics import sink as analytics_sink
from orchestrator.observability.usage import (
    request_compactions as compactions,
    trajectory as usage_trajectory,
)
from orchestrator.settings import agent_backends
from tests.observability.analytics.analytics_jsonl_helpers import read_records
from tests.observability.analytics.trajectories import trajectories_test_support as support
from tests.observability.usage import (
    usage_agy_stream_capture as agy_capture,
    usage_claude_request_branches as branches,
    usage_claude_request_streams as stream,
)

_COLLECTOR = "parse_agent_request_usage"
_REQUEST_USAGE = "request_usage"
_MARKERS = "markers"
_ERROR = "ERROR"
_OUTPUT = 40
_MESSAGE = stream.message("msg_a", _OUTPUT)
# A Claude run whose context was compacted once before its one message.
_COMPACTED = "\n".join((
    stream.init(),
    branches.compact_boundary(),
    *_MESSAGE,
    branches.terminal(),
))
_AGY_STDOUT = "\n".join(agy_capture.FRESH_RUN)
_INPUT_TOKENS = stream.START_COUNTS[0]
_ONE_COMPACTION = (1, compactions.COMPLETE)
_UNAVAILABLE = (None, compactions.UNAVAILABLE)
_UNSTATED = (None, None)
# The two steps the record's fields are made in: the count read off the collection, and the fields it is written as.
_COUNT_STEPS = ("of", "to_dict")


def _counting_collector():
    """The collector, patched on the owner the trajectory sink reaches it through, so every call it takes is seen."""
    return patch.object(usage_trajectory, _COLLECTOR, wraps=usage_trajectory.parse_agent_request_usage)


class CompactionFieldSinkTest(support.RecordAgentExitTrajectorySupport):
    """Which records carry the count, by which sinks are on, and how many collections one exit makes."""

    def test_both_sinks_share_one_collection(self) -> None:
        with _counting_collector() as collector:
            record, baseline = self._written_records(stdout=_COMPACTED)
            collector.assert_called_once()
        written = baseline[0]
        self.assertEqual(support.compactions_stated(written), _ONE_COMPACTION)
        self.assertNotIn(_REQUEST_USAGE, written)
        self.assertEqual(len(record[_REQUEST_USAGE][_MARKERS]), 1)

    def test_trajectory_sink_off_states_no_count(self) -> None:
        with tempfile.TemporaryDirectory() as sink_dir, _counting_collector() as collector:
            analytics_path = Path(sink_dir) / support.ANALYTICS_FILENAME
            self._emit(stdout=_COMPACTED, analytics_path=analytics_path)
            collector.assert_not_called()
            baseline = read_records(analytics_path)
        self.assertEqual(support.compactions_stated(baseline[0]), _UNSTATED)

    def test_analytics_sink_off_collects_once(self) -> None:
        with tempfile.TemporaryDirectory() as sink_dir, _counting_collector() as collector:
            trajectory_path = Path(sink_dir) / support.TRAJECTORY_FILENAME
            self._emit(stdout=_COMPACTED, traj_path=trajectory_path)
            collector.assert_called_once()
            written = read_records(trajectory_path)
            files = sorted(path.name for path in Path(sink_dir).iterdir())
        self.assertEqual(files, [support.TRAJECTORY_FILENAME])
        self.assertEqual(len(written[0][_REQUEST_USAGE][_MARKERS]), 1)

    def test_no_marking_source_is_unavailable(self) -> None:
        _, baseline = self._written_records(stdout=_AGY_STDOUT, backend=agent_backends.AGY)
        self.assertEqual(support.compactions_stated(baseline[0]), _UNAVAILABLE)


class CompactionFieldFailureTest(support.RecordAgentExitTrajectorySupport):
    """A collection or a count that fails costs the records nothing but the count."""

    def test_a_failed_collection_is_unavailable(self) -> None:
        failing = patch.object(usage_trajectory, _COLLECTOR, side_effect=RuntimeError("collector boom"))
        with failing, self.assertLogs(analytics_sink.log, level=_ERROR):
            record, baseline = self._written_records(stdout=_COMPACTED)
        written = baseline[0]
        self.assertEqual(support.compactions_stated(written), _UNAVAILABLE)
        self.assertEqual(written[support.INPUT_TOKENS_KEY], _INPUT_TOKENS)
        self.assertEqual(record[_REQUEST_USAGE]["coverage"]["reasons"], {"collector-error": 1})

    def test_a_failed_count_is_left_off(self) -> None:
        # Reading the count off the collection and turning it into the
        # record's fields fail alike: both leave the fields off and the rest of
        # either record as written.
        for step in _COUNT_STEPS:
            failing = patch.object(compactions.CompactionCount, step, side_effect=RuntimeError("count boom"))
            with self.subTest(step=step), failing, self.assertLogs(analytics_sink.log, level=_ERROR):
                record, baseline = self._written_records(stdout=_COMPACTED)
                written = baseline[0]
                self.assertEqual(support.compactions_stated(written), _UNSTATED)
                self.assertEqual(written[support.INPUT_TOKENS_KEY], _INPUT_TOKENS)
                self.assertEqual(len(record[_REQUEST_USAGE][_MARKERS]), 1)
