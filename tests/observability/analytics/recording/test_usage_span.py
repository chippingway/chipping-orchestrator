# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The span an exit prices its usage over ends before its request collection runs.

However long the collection takes, it moves no run across a dated rate change, so a run's cost is the same whichever
sinks are on.
"""

import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from orchestrator.observability.usage import cost_evidence, price_catalogue, trajectory as usage_trajectory
from orchestrator.settings import agent_backends
from tests.observability.analytics.analytics_jsonl_helpers import read_records
from tests.observability.analytics.trajectories import trajectories_test_support as support
from tests.observability.usage import usage_agy_stream_capture as agy_capture

_COLLECTOR = "parse_agent_request_usage"
_COLLECT = usage_trajectory.parse_agent_request_usage
_AGY_STDOUT = "\n".join(agy_capture.FRESH_RUN)
# Gemini 3.8 Flash's first rates end with 2026-12-31 in UTC+14, at 10:00 UTC: an exit 5 ms before that, and a
# collection taking 10 ms, which would carry a span ending after it onto the next rates' date.
_BEFORE_A_RATE_CHANGE = datetime.fromisoformat("2026-12-31T09:59:59.995+00:00")
_COLLECTION_TIME = timedelta(milliseconds=10)


class _SlowCollector:
    """The request collector, moving its clock on by `_COLLECTION_TIME` as it collects."""

    def __init__(self, clock: MagicMock) -> None:
        self._clock = clock

    def __call__(self, *args, **kwargs):
        self._clock.now.return_value += _COLLECTION_TIME
        return _COLLECT(*args, **kwargs)


class ExitUsageSpanTest(support.RecordAgentExitTrajectorySupport):
    """An Antigravity exit just before a dated rate change, recorded with the trajectory sink off and on."""

    def test_the_span_ends_before_the_collection(self) -> None:
        # With the sink off nothing of the run is collected; with it on the collection takes the clock past the change,
        # and the run is still priced at the rates in effect as its exit began.
        quiet = self._recorded_cost(trajectory=False)
        self.assertEqual(quiet.completeness, cost_evidence.COMPLETE)
        self.assertEqual(self._recorded_cost(trajectory=True), quiet)

    def _recorded_cost(self, *, trajectory: bool) -> cost_evidence.CostEvidence:
        clock = MagicMock(wraps=datetime)
        clock.now.return_value = _BEFORE_A_RATE_CHANGE
        slow = patch.object(usage_trajectory, _COLLECTOR, side_effect=_SlowCollector(clock))
        with tempfile.TemporaryDirectory() as sink_dir, slow, patch.object(price_catalogue, "datetime", clock):
            analytics_path = Path(sink_dir) / support.ANALYTICS_FILENAME
            trajectory_path = Path(sink_dir) / support.TRAJECTORY_FILENAME if trajectory else None
            self._emit(
                stdout=_AGY_STDOUT,
                backend=agent_backends.AGY,
                analytics_path=analytics_path,
                traj_path=trajectory_path,
            )
            return cost_evidence.recorded_cost(read_records(analytics_path)[0])
