# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A Codex run's `request_usage` as a trajectory record stores it, read off its native session log at exit."""

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from orchestrator.observability.analytics import sink as analytics_sink
from orchestrator.observability.analytics.trajectories import codex_sessions, models as trajectory_limits
from orchestrator.observability.usage import (
    request_compactions as compactions,
    request_coverage as coverage,
    request_scan,
    trajectory as usage_trajectory,
    unpriced,
)
from orchestrator.settings import agent_backends
from tests.observability.analytics.analytics_jsonl_helpers import read_records
from tests.observability.analytics.trajectories import (
    codex_session_support as sessions,
    trajectories_test_support as support,
)
from tests.observability.usage import usage_codex_native_capture as capture, usage_request_cases as request_cases

_REQUEST_USAGE = "request_usage"
_COVERAGE = "coverage"
_SAMPLES = "samples"
_REASONS = "reasons"
_COLLECTOR = "parse_agent_request_usage"
_LOOKUP = "discovered_log"
_UNPRICED_MODEL = "unpriced-model"
# A model charging cache writes by lifetime, and the fields a record states its cost in.
_LIFETIME_MODEL = capture.SWITCHED_MODEL
_COST_FIELDS = ("cost_usd", "cost_source", "cost_evidence", unpriced.UNPRICED_REASONS)
_PRIVATE = (capture.TEXT_CANARY, capture.CREDENTIAL_CANARY, capture.WORKSPACE)
_FRESH_INPUT = 37000
_FRESH_STDOUT = capture.FRESH.stdout
# The fresh run's stdout beside a line the JSON decoder refuses although it parses.
_REFUSED_STDOUT = f"{_FRESH_STDOUT}\n{request_cases.REFUSED_LINE}"
_FAILED = coverage.RequestUsage.failed().summary(0, 0)
_UNTIMED = frozenset(("ts", _REQUEST_USAGE))
# The ways a run ends before its turn does, each with its exit code and whether it timed out.
_UNFINISHED = (
    ("interrupted", -15, False),
    ("timed out", -1, True),
    ("failed", 1, False),
)
# Each captured invocation, read against the log as it stood at its exit, and the compactions its own lines mark: the
# switched resume's `compacted` line once -- not the `ContextCompaction` item repeating it, its model switch, or the
# context estimate after it -- and none for the resume after it, whose log still holds that line.
_COUNTED = (
    ("fresh", capture.FRESH, (0, compactions.COMPLETE)),
    ("switched", capture.SWITCHED, (1, compactions.COMPLETE)),
    ("resumed past the compaction", capture.LAST, (0, compactions.COMPLETE)),
)
_UNAVAILABLE = (None, compactions.UNAVAILABLE)
# Read bounds cutting the switched resume's scan short: at the line its own begin at, so none of them is read, and three
# lines past it, short of its `compacted` line.
_CUT_SCANS = (
    ("before the invocation", capture.SWITCHED.start, _UNAVAILABLE),
    ("inside the invocation", capture.SWITCHED.start + 3, (0, compactions.PARTIAL)),
)


def _positions(record: dict) -> list[int]:
    samples = record[_REQUEST_USAGE].get(_SAMPLES, ())
    return [sample["position"] for sample in samples]


def _reasons(record: dict) -> dict[str, int]:
    return record[_REQUEST_USAGE][_COVERAGE][_REASONS]


def _marked(record: dict) -> list[str]:
    return [marker["kind"] for marker in record[_REQUEST_USAGE].get("markers", ())]


def _without_requests(record: dict) -> dict:
    """A written record without its request usage or the moment it was written."""
    return {name: field_value for name, field_value in record.items() if name not in _UNTIMED}


class _CodexRecordTest(support.RecordAgentExitTrajectorySupport):
    """A Codex exit written against a `CODEX_HOME` of the test's own, its launch observed there."""

    def setUp(self) -> None:
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def _exit(self, invocation: capture.Invocation, **options) -> dict:
        """The exit options of `invocation`, its launch observed against this test's home."""
        options.setdefault("session_id", capture.SESSION_ID)
        resumed = capture.SESSION_ID if invocation.resumed else None
        return {
            "stdout": invocation.stdout,
            "backend": agent_backends.CODEX,
            "resume_session_id": resumed,
            "launch_observation": sessions.launch(self.home, invocation),
            **options,
        }

    def _codex_record(self, invocation: capture.Invocation, **options) -> tuple[dict, list[dict]]:
        return self._written_records(**self._exit(invocation, **options))


class CodexRequestUsageRecordTest(_CodexRecordTest):
    """One tracked Codex exit writes its own requests beside the trajectory, and changes nothing else it says."""

    def test_the_record_carries_its_requests(self) -> None:
        # Collected or not, the run's usage, its timeline, and its item accounting are what they would be; a model with
        # no price stays unpriced however its requests are sized.
        sessions.write_log(self.home, capture.log_text(capture.FRESH.end))
        record, baseline = self._codex_record(capture.FRESH, fallback_model=_UNPRICED_MODEL)
        with patch.object(usage_trajectory, _COLLECTOR, return_value=None):
            uncollected, _ = self._codex_record(capture.FRESH, fallback_model=_UNPRICED_MODEL)
        request_usage = record[_REQUEST_USAGE]
        self.assertEqual(_positions(record), [13, 18, 22])
        self.assertEqual(request_usage[_COVERAGE]["status"], coverage.COMPLETE)
        self.assertEqual(len(request_usage["checkpoints"]), 3)
        self.assertEqual(_without_requests(record), _without_requests(uncollected))
        self.assertIsNone(record["run_usage"]["cost_usd"])
        self.assertNotIn(_REQUEST_USAGE, baseline[0])

    def test_unfinished_runs_keep_their_requests(self) -> None:
        sessions.write_log(self.home, capture.log_text(capture.INTERRUPTED.end))
        for name, exit_code, timed_out in _UNFINISHED:
            with self.subTest(name):
                record, _ = self._codex_record(capture.INTERRUPTED, exit_code=exit_code, timed_out=timed_out)
                self.assertEqual(_positions(record), [69])
                self.assertEqual(_reasons(record), {coverage.NO_TERMINAL_RESULT: 1})

    def test_a_refused_stream_keeps_its_requests(self) -> None:
        # Stdout the run parsers refuse publishes no total and reconstructs nothing, yet the native log is still the
        # run's own, so its requests ride a record marked refused, naming no trajectory turn.
        sessions.write_log(self.home, capture.log_text(capture.FRESH.end))
        with self.assertLogs(analytics_sink.log, level="ERROR"):
            record, baseline = self._codex_record(capture.FRESH, stdout=_REFUSED_STDOUT)
        self.assertEqual(baseline, [])
        self.assertTrue(record["stream_refused"])
        self.assertNotIn("run_usage", record)
        self.assertEqual(_positions(record), [13, 18, 22])
        self.assertNotIn("trajectory_turn", json.dumps(record))

    def test_the_record_budget_holds_its_requests(self) -> None:
        # The samples are drawn from the record budget as any run's are: one no sample fits keeps the coverage and the
        # checkpoints, and says how many samples it dropped.
        sessions.write_log(self.home, capture.log_text(capture.FRESH.end))
        with patch.object(trajectory_limits, "TRAJECTORY_RECORD_BUDGET", 1):
            record, _ = self._codex_record(capture.FRESH)
        request_usage = record[_REQUEST_USAGE]
        self.assertNotIn(_SAMPLES, request_usage)
        self.assertEqual(request_usage[_COVERAGE]["status"], coverage.STORAGE_TRUNCATED)
        self.assertEqual(_reasons(record), {coverage.STORAGE_BUDGET: 3})
        self.assertEqual(len(request_usage["checkpoints"]), 3)
        self.assertTrue(record["truncated"])

    def test_invocations_count_their_own_compactions(self) -> None:
        # The baseline record states the count the trajectory's own markers hold, over the whole invocation.
        for name, invocation, stated in _COUNTED:
            with self.subTest(name):
                sessions.write_log(self.home, capture.log_text(invocation.end))
                record, baseline = self._codex_record(invocation)
                self.assertEqual(support.compactions_stated(baseline[0]), stated)
                self.assertEqual(_marked(record).count("compaction"), stated[0])

    def test_the_record_budget_leaves_the_count_whole(self) -> None:
        # The count is read off the collection before the record budget draws its markers, so a trajectory keeping
        # none of them leaves the baseline record's count as the scan found it.
        sessions.write_log(self.home, capture.log_text(capture.SWITCHED.end))
        with patch.object(trajectory_limits, "TRAJECTORY_RECORD_BUDGET", 1):
            record, baseline = self._codex_record(capture.SWITCHED)
        # Both samples and both markers -- the compaction and the model switch -- are dropped.
        self.assertEqual(_marked(record), [])
        self.assertEqual(_reasons(record), {coverage.STORAGE_BUDGET: 4})
        self.assertEqual(support.compactions_stated(baseline[0]), (1, compactions.COMPLETE))

    def test_no_text_or_credential(self) -> None:
        sessions.write_log(self.home, capture.log_text())
        record, _ = self._codex_record(capture.LAST)
        serialized = json.dumps(record[_REQUEST_USAGE])
        self.assertEqual(_positions(record), [78])
        for private in _PRIVATE:
            with self.subTest(private=private):
                self.assertNotIn(private, serialized)


class CodexRequestUsageFailureTest(_CodexRecordTest):
    """A log the exit cannot read costs the record nothing but the field's samples, and the sink off records none."""

    def test_no_log_and_no_session(self) -> None:
        # A log the lookup cannot find, and a run that returned no session -- which is looked up nowhere -- each
        # leave the trajectory and the baseline record whole, the field saying why it holds nothing.
        record, baseline = self._codex_record(capture.FRESH)
        with patch.object(codex_sessions, _LOOKUP) as lookup:
            unnamed, _ = self._codex_record(capture.FRESH, session_id=None)
            lookup.assert_not_called()
        self.assertEqual(_reasons(record), {coverage.NATIVE_LOG_MISSING: 1})
        self.assertEqual(_reasons(unnamed), {coverage.NO_SESSION_IDENTITY: 1})
        self.assertEqual(record[support.OUTPUT_KEY], "Done.")
        self.assertEqual(len(baseline), 1)
        self.assertEqual(support.compactions_stated(baseline[0]), _UNAVAILABLE)

    def test_a_failing_lookup_keeps_everything_else(self) -> None:
        failing = patch.object(codex_sessions, _LOOKUP, side_effect=RuntimeError("lookup boom"))
        with failing, self.assertLogs(analytics_sink.log, level="ERROR"):
            record, baseline = self._codex_record(capture.FRESH)
        self.assertEqual(record[_REQUEST_USAGE], {_COVERAGE: _FAILED})
        self.assertEqual(record[support.OUTPUT_KEY], "Done.")
        self.assertEqual(baseline[0]["input_tokens"], _FRESH_INPUT)
        self.assertEqual(support.compactions_stated(baseline[0]), _UNAVAILABLE)

    def test_a_cut_scan_counts_only_what_it_reached(self) -> None:
        # A scan stopping before the resume's own lines read none of them, so it states no count rather than a zero;
        # one stopping among them states what it reached as a floor.
        sessions.write_log(self.home, capture.log_text(capture.SWITCHED.end))
        for name, bound, stated in _CUT_SCANS:
            with self.subTest(name), patch.object(request_scan, "MAX_EVENTS", bound):
                record, (written,) = self._codex_record(capture.SWITCHED)
                self.assertIn(coverage.SCAN_LIMIT, _reasons(record))
                self.assertEqual(support.compactions_stated(written), stated)

    def test_a_disabled_sink_prices_alike(self) -> None:
        # The log is read with the trajectory sink off too, since the estimate prices each request it sizes: the
        # baseline record states the cost it states with the sink on -- the third request's zero write count a reason
        # the stdout record alone would not give -- and no compaction count.
        sessions.write_log(self.home, capture.log_text(capture.FRESH.end))
        exit_options = self._exit(capture.FRESH, fallback_model=_LIFETIME_MODEL)
        analytics_path = self.home / support.ANALYTICS_FILENAME
        self._emit(**exit_options, analytics_path=analytics_path)
        baseline = read_records(analytics_path)[0]
        recorded = self._written_records(**exit_options)[1][0]
        self.assertEqual(support.compactions_stated(baseline), (None, None))
        self.assertEqual(
            [baseline.get(name) for name in _COST_FIELDS],
            [recorded.get(name) for name in _COST_FIELDS],
        )
        self.assertEqual(
            [reason[unpriced.REASON] for reason in baseline[unpriced.UNPRICED_REASONS]],
            [unpriced.MISSING_CACHE_WRITE_COUNT, unpriced.MISSING_CACHE_WRITE_LIFETIME],
        )
