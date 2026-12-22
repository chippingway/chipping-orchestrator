# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One tracked Codex run has one cost, priced off the requests its native session log sizes whatever the sinks.

The run's `agent_exit` record, its trajectory `run_usage`, the analytics row the sync files from that record, and the
issue's pinned totals all state the cost the tracked spawn parsed, with the trajectory sink on or off. A native session
log the exit cannot find or read leaves the run priced on its stdout record, its accounting and its record whole.
"""
import os
import unittest
from typing import NamedTuple
from unittest.mock import Mock, patch

from orchestrator.agents.models import AgentResult
from orchestrator.observability.analytics import settings as analytics_settings, sink as analytics_sink
from orchestrator.observability.analytics.sync import columns as sync_columns, evidence as sync_evidence
from orchestrator.observability.analytics.trajectories import codex_launch, codex_sessions
from orchestrator.observability.usage import cost_evidence as usage_cost, metrics as usage_metrics, unpriced
from orchestrator.workflow.engine import usage as engine_usage
from tests.observability.usage import (
    usage_codex_native_capture as capture,
    usage_codex_pricing_cases as pricing,
    usage_codex_request_cases as codex,
)
from tests.workflow.engine import usage_test_support as support

_ISSUE_NUMBER = 307
_PLACES = 9
_COST_EVIDENCE = usage_cost.COST_EVIDENCE
_PINNED_EVIDENCE = "issue_cost_evidence"
_COMPACTION_COVERAGE = "compaction_coverage"
_OPENAI_COLUMN = sync_columns.COST_AMOUNT_COLUMNS[usage_cost.OPENAI_API_ESTIMATE]
_REQUESTS = pricing.review_requests()
_STDOUT = pricing.stdout(_REQUESTS)
_FLOOR_REASONS = (unpriced.UnpricedReason(pricing.REVIEW_MODEL, unpriced.MISSING_CACHE_WRITE_COUNT),)
_UNPRICED = usage_cost.CostEvidence(usage_cost.INCOMPLETE).to_dict()
# The launch's clock, standing at the moment the appended invocation was launched.
_LAUNCH_CLOCK = Mock(now=Mock(return_value=codex.APPENDED_AT))
_RECORD_RULE_REASONS = (
    unpriced.UnpricedReason(pricing.REVIEW_MODEL, unpriced.INDETERMINATE_REQUEST_TIER),
    *_FLOOR_REASONS,
)


class _PricedRun(NamedTuple):
    """What one tracked run left: its result, its `agent_exit` record, its trajectory records, and its pinned totals."""

    agent_result: AgentResult
    exit_record: dict
    trajectories: list[dict]
    pinned: dict


class CodexRunCostTest(unittest.TestCase):
    """The review-shaped resume, its requests appended to the session's log, priced through the tracked spawn."""

    def test_one_run_has_one_cost(self) -> None:
        # The floor of the sized requests, wherever the run's cost is read, the trajectory sink on or off; the
        # compaction count stays the trajectory sink's.
        quiet = self._priced_run(trajectory=False)
        recorded = self._priced_run(trajectory=True)
        usage = quiet.agent_result.usage
        self.assertAlmostEqual(usage.cost_evidence.total_usd, pricing.REVIEW_FLOOR_USD, places=_PLACES)
        self.assertEqual(usage.cost_evidence.completeness, usage_cost.INCOMPLETE)
        self.assertEqual(usage.unpriced_reasons, _FLOOR_REASONS)
        for run in (quiet, recorded):
            with self.subTest(trajectory=bool(run.trajectories)):
                self._assert_one_cost(run, usage)
        run_usage = recorded.trajectories[0]["run_usage"]
        self.assertEqual(run_usage[_COST_EVIDENCE], usage.cost_evidence.to_dict())
        self.assertNotIn(_COMPACTION_COVERAGE, quiet.exit_record)
        self.assertIn(_COMPACTION_COVERAGE, recorded.exit_record)

    def test_a_failing_lookup_keeps_the_record_rule(self) -> None:
        failing = patch.object(codex_sessions, "discovered_log", side_effect=OSError("lookup boom"))
        with failing, self.assertLogs(analytics_sink.log, level="ERROR"):
            run = self._priced_run(trajectory=False)
        self._assert_record_rule(run)

    def test_a_missing_log_keeps_the_record_rule(self) -> None:
        # A resume whose session has no log at its launch: the launch counts no line of one, so the exit places none of
        # the lines the process then writes and looks nothing up.
        self._assert_record_rule(self._priced_run(trajectory=False, written=False))

    def _assert_one_cost(self, run: _PricedRun, usage: usage_metrics.UsageMetrics) -> None:
        """`run` states the cost `usage` does: on its result, its `agent_exit` record, the row the sync files from that
        record, and the issue's pinned totals."""
        evidence = usage.cost_evidence.to_dict()
        columns = sync_evidence.derived_columns(run.exit_record)
        self.assertEqual(run.agent_result.usage.to_dict(), usage.to_dict())
        self.assertEqual(run.exit_record[_COST_EVIDENCE], evidence)
        self.assertEqual(run.pinned[_PINNED_EVIDENCE], evidence)
        self.assertIsNone(run.exit_record.get(usage_cost.COST_USD))
        self.assertEqual(columns[sync_columns.COST_COMPLETENESS], usage_cost.INCOMPLETE)
        self.assertAlmostEqual(columns[_OPENAI_COLUMN], pricing.REVIEW_FLOOR_USD, places=_PLACES)

    def _assert_record_rule(self, run: _PricedRun) -> None:
        """`run` priced on its stdout record, its record written and its accounting counted alike."""
        self.assertEqual(run.agent_result.usage.unpriced_reasons, _RECORD_RULE_REASONS)
        self.assertEqual(run.exit_record[_COST_EVIDENCE], _UNPRICED)
        self.assertEqual(run.pinned[_PINNED_EVIDENCE], _UNPRICED)
        self.assertEqual(run.exit_record["input_tokens"], pricing.REVIEW_INPUT)

    def _priced_run(self, *, trajectory: bool, written: bool = True) -> _PricedRun:
        """Resume the captured session once, its process appending the review's requests to a fresh copy of its log.

        `written` false leaves the session with no log at its launch; the process still writes one.
        """
        home = support._analytics_path(self, "codex-pricing-", "codex-home")
        self._log = home.joinpath("sessions", *capture.DAY, capture.LOG_NAME)
        self._log.parent.mkdir(parents=True)
        if written:
            self._log.write_text(capture.log_text(), encoding="utf-8")
        analytics_path = support._analytics_path(self, "codex-pricing-")
        trajectory_path = support._analytics_path(self, "codex-pricing-", "trajectory.jsonl") if trajectory else None
        gh = support.FakeGitHubClient()
        with (
            patch.dict(os.environ, {"CODEX_HOME": str(home)}),
            patch.object(analytics_settings, support._ANALYTICS_PATH_ATTR, analytics_path),
            patch.object(analytics_settings, support._TRAJECTORY_PATH_ATTR, trajectory_path),
            patch.object(codex_launch, "datetime", _LAUNCH_CLOCK),
            patch.object(support.agent_runner, support._RUN_AGENT_ATTR, side_effect=self._process),
        ):
            agent_result = engine_usage._run_agent_tracked(
                gh, support._tracked_budget(gh, _ISSUE_NUMBER),
                agent_role=support.ROLE_REVIEWER,
                stage=support.STAGE_VALIDATING,
                backend=support.BACKEND_CODEX,
                prompt="p",
                cwd=support._FAKE_WT,
                agent_spec=support.BACKEND_CODEX,
                resume_session_id=capture.SESSION_ID,
                extra_args=("-m", pricing.REVIEW_MODEL),
            )
        return _PricedRun(
            agent_result,
            support._analytics_records(analytics_path, event=support.EVENT_AGENT_EXIT)[0],
            [] if trajectory_path is None else support._analytics_records(trajectory_path),
            gh.pinned_data(_ISSUE_NUMBER),
        )

    def _process(self, *_: object, **_options: object) -> AgentResult:
        """The process: it appends its turn's requests to the session's log, then returns."""
        with self._log.open("a", encoding="utf-8") as log:
            log.writelines(f"{line}\n" for line in pricing.log_lines(_REQUESTS))
        return AgentResult(capture.SESSION_ID, "", 0, False, _STDOUT, "")


if __name__ == "__main__":
    unittest.main()
