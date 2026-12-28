# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Analytics agent-exit skill-return tests."""

from unittest.mock import MagicMock

from orchestrator.observability.analytics import sink as analytics_sink
from tests.observability.analytics.analytics_recording_cases import (
    claude_stdout_with_skills as _claude_stdout_with_skills,
)
from tests.observability.analytics.recording import skill_recording_test_support as _support

_DEVELOP = "develop"


_REVIEW = "review"


class RecordAgentExitSkillReturnTest(_support.RecordAgentExitSkillSupport):
    def test_returns_triggered_list_when_switch_on(self) -> None:
        # The return value is the de-duplicated first-seen list the audit
        # emitter consumes -- here develop fires twice, review once.
        triggered = self._record(
            stdout=_claude_stdout_with_skills(
                skills=(_DEVELOP, _DEVELOP, _REVIEW),
            ),
            track=True,
        )
        self.assertEqual(triggered, [_DEVELOP, _REVIEW])

    def test_returns_none_when_switch_off(self) -> None:
        triggered = self._record(
            stdout=_claude_stdout_with_skills(skills=(_DEVELOP,)),
            track=False,
        )
        self.assertIsNone(triggered)

    def test_returns_none_when_nothing_triggered(self) -> None:
        triggered = self._record(
            stdout=_claude_stdout_with_skills(skills=()),
            track=True,
        )
        self.assertIsNone(triggered)

    def test_returns_none_on_skill_parse_failure(self) -> None:
        # A skill-parse bug returns None (no events) but still emits baseline.
        with self.assertLogs(analytics_sink.log, level="ERROR"):
            triggered = self._record(
                stdout=_claude_stdout_with_skills(skills=(_DEVELOP,)),
                track=True,
                parse=MagicMock(side_effect=RuntimeError("boom")),
            )
        self.assertIsNone(triggered)
