# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many sessions that could have used a skill actually did.

The denominator is what separates this read from the matrix beside it. A
matrix cell counts runs against the runs of its cohort; an adoption cell counts
*sessions that were offered a skill* against the ones that loaded it, so a
skill offered to two sessions and used by one reads 50% no matter how many
times either session ran. What makes a session, an offer, and a load is in the
session-aware skill adoption section behind
`docs/observability.md#analytics-sink-analytics_log_path`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from orchestrator.observability.analytics.query.execution import ReadQuery
from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.analytics.query.skill_models import SkillAdoptionRow
from orchestrator.observability.analytics.query.skill_provenance import (
    repo_skill_provenance,
)
from orchestrator.observability.analytics.query.skill_sessions import (
    SessionEvidence,
    SkillWindowRun,
    skill_session_evidence,
    skill_window_rows,
)
from orchestrator.observability.analytics.query.skill_values import (
    SkillCell,
    SkillCohort,
)

# The cap `get_skill_adoption` applies when its caller names no `limit`.
SKILL_ADOPTION_ROW_LIMIT = 100


@dataclass
class SkillAdoption:
    """Per-`(repo, role, backend, skill, level)` counts and diagnostics."""

    cohort_runs: dict[SkillCohort, int] = field(default_factory=dict)
    sessions: dict[SkillCell, int] = field(default_factory=dict)
    adopted: dict[SkillCell, int] = field(default_factory=dict)
    load_rows: dict[SkillCell, int] = field(default_factory=dict)
    incidental: dict[SkillCell, int] = field(default_factory=dict)

    @classmethod
    def build(
        cls,
        window_runs: Sequence[SkillWindowRun],
        evidence: dict[str, SessionEvidence],
    ) -> SkillAdoption:
        counts = cls()
        session_cohorts: dict[str, set[SkillCohort]] = {}
        for run in window_runs:
            counts._observe_window(run)
            session_cohorts.setdefault(run.session_key, set()).add(run.cohort)
        counts._count_sessions(session_cohorts, evidence)
        return counts

    def keys(self) -> set[SkillCell]:
        # Every available cell plus any cell that only shows in the window
        # diagnostics (a purely incidental reference, or a load whose session
        # reported a different availability set or none) so no window
        # observation is dropped.
        keys = set(self.sessions)
        keys.update(self.load_rows)
        keys.update(self.incidental)
        return keys

    def order_key(self, key: SkillCell) -> list:
        # Widest reach first -- sessions offered, then sessions adopting, then
        # the busiest cohort -- with the cell's naming columns as the tiebreak.
        return [
            -self.sessions.get(key, 0),
            -self.adopted.get(key, 0),
            -self.cohort_runs.get(key.cohort, 0),
            *key,
        ]

    def as_row(self, key: SkillCell) -> SkillAdoptionRow:
        return SkillAdoptionRow(
            repo=key.repo,
            skill=key.skill,
            agent_role=key.agent_role,
            backend=key.backend,
            level=key.level,
            sessions=self.sessions.get(key, 0),
            adopted=self.adopted.get(key, 0),
            invocations=self.cohort_runs.get(key.cohort, 0),
            load_rows=self.load_rows.get(key, 0),
            incidental=self.incidental.get(key, 0),
        )

    def _observe_window(self, run: SkillWindowRun) -> None:
        cohort = run.cohort
        self.cohort_runs[cohort] = self.cohort_runs.get(cohort, 0) + 1
        for loaded in run.triggered:
            key = SkillCell(*cohort, *loaded)
            self.load_rows[key] = self.load_rows.get(key, 0) + 1
        for referenced in run.incidental:
            key = SkillCell(*cohort, *referenced)
            self.incidental[key] = self.incidental.get(key, 0) + 1

    def _count_sessions(
        self,
        session_cohorts: dict[str, set[SkillCohort]],
        evidence: dict[str, SessionEvidence],
    ) -> None:
        for session_key, cohorts in session_cohorts.items():
            session = evidence.get(session_key)
            if session is None:
                continue
            self._count_session(cohorts, session)

    def _count_session(
        self,
        cohorts: set[SkillCohort],
        session: SessionEvidence,
    ) -> None:
        for cohort in cohorts:
            for offered in session.available:
                key = SkillCell(*cohort, *offered)
                self.sessions[key] = self.sessions.get(key, 0) + 1
                if offered in session.adopted:
                    self.adopted[key] = self.adopted.get(key, 0) + 1


def skill_adoption_rows(
    query: ReadQuery,
    filters: WindowFilters,
    limit: int,
) -> list[SkillAdoptionRow]:
    """Return the per-session adoption cells, ranked, and cut to a positive `limit`."""
    provenance = repo_skill_provenance(query, filters)
    window_runs = skill_window_rows(query, filters, provenance)
    evidence = skill_session_evidence(query, filters, window_runs, provenance)
    counts = SkillAdoption.build(window_runs, evidence)
    keys = sorted(counts.keys(), key=counts.order_key)
    if limit > 0:
        keys = keys[:limit]
    return [counts.as_row(key) for key in keys]
