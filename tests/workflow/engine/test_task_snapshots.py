# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Eligibility for a live observation and the public result received by the stage."""
from __future__ import annotations

import unittest
from dataclasses import replace
from unittest.mock import patch

from orchestrator.agents.models import AgentInvocation, AgentResult, TerminalFailure, ToolLifecycle
from orchestrator.observability.analytics import settings
from orchestrator.workflow.engine import report_minting, report_records, task_snapshots
from orchestrator.workflow.engine.prompt_inputs import DeveloperPrompt
from tests.support import task_snapshots as fixtures
from tests.workflow.engine import completion_test_support as completions

_STAGE = "resolving_conflict"
_LINE = fixtures.snapshot_line()
_REPLY = "Which change should I keep?"
# A prompt handing the run no requirements and no finding.
_UNASKED = DeveloperPrompt("", None)
_RUN = AgentResult(
    None, f"{_LINE}\n{_REPLY}", 0, False, "", "ANALYTICS: CLI diagnostics",
    invocation=AgentInvocation("org/repo", 1, 2, 0, 3, "0123456789abcdef"),
)


class TaskSnapshotsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.sink = self.enterContext(fixtures.collection(True))
        self.enterContext(patch.object(settings, "ANALYTICS_LOG_PATH", self.sink))
        self.world = completions.seeded()

    def test_only_identified_completed_runs_record(self) -> None:
        for changes in (
            {"invocation": None}, {"unfinished_steps": (ToolLifecycle(1, "run_command", "ACTIVE"),)},
            {"terminal_failure": TerminalFailure(1)}, {"invoked": False}, {"timed_out": True},
        ):
            with self.subTest(changes=changes):
                public = self._receive(replace(_RUN, **changes))
                self.assertEqual(public.last_message, _REPLY)
                self.assertEqual(public.stderr, _RUN.stderr)
                self.assertEqual(fixtures.observations(self.sink), [])
        public = self._receive(_RUN)
        self._receive(public)
        self.assertEqual(fixtures.verdicts(self.sink), [("task_snapshot", "no_marker")])

    def test_public_prose_and_unsupported_headers(self) -> None:
        prose = "ANALYTICS: the event name changed."
        public = self._receive(replace(_RUN, last_message=prose))
        self.assertEqual(replace(public).last_message, prose)
        self.assertEqual(fixtures.observations(self.sink), [])
        for header in (_LINE.replace("v1", "v2"), _LINE.replace("task-snapshot", "other-kind")):
            with self.subTest(header=header):
                self.sink.unlink(missing_ok=True)
                supplied = self._receive(replace(_RUN, last_message=header))
                self.assertIs(type(public), type(supplied))
                self.assertEqual(replace(supplied).last_message, header)
                self.assertEqual(fixtures.verdicts(self.sink), [("unsupported", "no_marker")])

    def test_snapshot_matches_the_report_baseline(self) -> None:
        for road in (None, replace(completions.IMPLEMENTATION, requirements_revision="")):
            with self.subTest(road=road):
                self.sink.unlink(missing_ok=True)
                report = self._record_report(road)
                self.assertEqual(report.requirements_revision, completions.REQUIREMENTS)
                expected = f"{completions.REPO}#{completions.ISSUE}@{report.requirements_revision}"
                rows = fixtures.observations(self.sink)
                self.assertEqual([row["task_ref"] for row in rows], [expected])
                self.assertNotIn("requirements_revision", rows[0])

    def test_verified_snapshot_with_a_tab(self) -> None:
        line = _LINE.replace("v1 ", "v1\t")
        returned = replace(_RUN, last_message=f"{line}\n{completions.VERIFIED}")
        public = self._receive(returned)
        self.assertEqual(public.last_message, completions.VERIFIED)
        self.assertEqual(fixtures.verdicts(self.sink), [("task_snapshot", "verified")])

    def _receive(self, returned):
        return task_snapshots.receive(returned, _STAGE, None, _UNASKED, self.world.state)

    def _record_report(self, road):
        world = self.world
        returned = completions.returned(world.invocation(), f"{_LINE}\n{completions.READY}")
        public = task_snapshots.receive(returned, "implementing", road, _UNASKED, world.state)
        handed = report_records.HandedRun(completions.IMPLEMENTATION.origin)
        return report_minting.delivered_report(world.github, world.issue, world.state, public, handed)
