# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Analytics agent-exit skill-evidence tests."""

import tempfile
from pathlib import Path

from tests.observability.analytics.analytics_recording_cases import (
    codex_stdout_with_skills as _codex_stdout_with_skills,
)
from tests.observability.analytics.recording import skill_recording_test_support as _support

_ANALYTICS_FILENAME = 'a.jsonl'


_CODEX = "codex"


_DEVELOP = "develop"


_REVIEW = "review"


_SKILLS_TRIGGERED = "skills_triggered"


_SKILLS_TRIGGERED_COUNT = "skills_triggered_count"


_SKILLS_EVIDENCE = "skills_evidence"


_SKILLS_INCIDENTAL = "skills_incidental"


_SKILLS_INCIDENTAL_COUNT = "skills_incidental_count"


class RecordAgentExitSkillEvidenceTest(_support.RecordAgentExitSkillSupport):
    def test_codex_records_inferred_and_incidental(self) -> None:
        # A codex run that directly reads review/SKILL.md (an inferred load)
        # and runs `git diff` over a changed develop/SKILL.md (an incidental
        # reference) records the load in `skills_triggered` with `inferred`
        # evidence and the reference in the separate incidental bucket -- never
        # in the triggered set or its count.
        with tempfile.TemporaryDirectory() as td:
            records = self._emit(
                Path(td) / _ANALYTICS_FILENAME,
                stdout=_codex_stdout_with_skills(
                    read=_REVIEW,
                    incidental=_DEVELOP,
                ),
                backend=_CODEX,
                track=True,
            )
        rec = records[0]
        self.assertEqual(rec[_SKILLS_TRIGGERED], [_REVIEW])
        self.assertEqual(rec[_SKILLS_TRIGGERED_COUNT], 1)
        self.assertEqual(rec[_SKILLS_EVIDENCE], {_REVIEW: "inferred"})
        self.assertEqual(rec[_SKILLS_INCIDENTAL], [_DEVELOP])
        self.assertEqual(rec[_SKILLS_INCIDENTAL_COUNT], 1)

    def test_codex_loaded_and_inspected_evidence(self) -> None:
        # A skill a codex run both reads and inspects persists in BOTH the
        # triggered / evidence fields and the incidental fields: the buckets
        # are independent, so a loaded skill keeps its incidental count while
        # the trigger set still excludes the inspection.
        with tempfile.TemporaryDirectory() as td:
            records = self._emit(
                Path(td) / _ANALYTICS_FILENAME,
                stdout=_codex_stdout_with_skills(
                    read=_REVIEW,
                    incidental=_REVIEW,
                ),
                backend=_CODEX,
                track=True,
            )
        rec = records[0]
        self.assertEqual(rec[_SKILLS_TRIGGERED], [_REVIEW])
        self.assertEqual(rec[_SKILLS_TRIGGERED_COUNT], 1)
        self.assertEqual(rec[_SKILLS_EVIDENCE], {_REVIEW: "inferred"})
        self.assertEqual(rec[_SKILLS_INCIDENTAL], [_REVIEW])
        self.assertEqual(rec[_SKILLS_INCIDENTAL_COUNT], 1)

    def test_incidental_run_omits_triggered_keys(self) -> None:
        # A run whose only SKILL.md reference is a `git diff` inspection records
        # the incidental bucket but leaves every triggered / evidence key
        # dropped, so the record cannot masquerade as a load.
        with tempfile.TemporaryDirectory() as td:
            records = self._emit(
                Path(td) / _ANALYTICS_FILENAME,
                stdout=_codex_stdout_with_skills(incidental=_DEVELOP),
                backend=_CODEX,
                track=True,
            )
        rec = records[0]
        self.assertEqual(rec[_SKILLS_INCIDENTAL], [_DEVELOP])
        self.assertEqual(rec[_SKILLS_INCIDENTAL_COUNT], 1)
        for key in (_SKILLS_TRIGGERED, _SKILLS_TRIGGERED_COUNT, _SKILLS_EVIDENCE):
            self.assertNotIn(key, rec)

    def test_returns_loaded_skills_not_incidental(self) -> None:
        # The value `record_agent_exit` returns -- the list the `skill_triggered`
        # audit emitter iterates -- carries only loaded skills, so an incidental
        # `git diff` reference never produces an audit event.
        triggered = self._record(
            stdout=_codex_stdout_with_skills(read=_REVIEW, incidental=_DEVELOP),
            track=True,
            backend=_CODEX,
        )
        self.assertEqual(triggered, [_REVIEW])
