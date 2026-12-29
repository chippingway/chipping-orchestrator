# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One logical session's identity, and the evidence gathered under it.

How the window and history scans are scoped, and why the catalog's level fill
reaches every category of evidence, is in the session-aware skill adoption
section behind `docs/observability.md#analytics-sink-analytics_log_path`.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from orchestrator.observability.analytics.query.conditions import (
    AGENT_EXIT_CONDITION,
    append_where_condition,
)
from orchestrator.observability.analytics.query.execution import ReadQuery
from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.analytics.query.predicates import build_window_where
from orchestrator.observability.analytics.query.skill_provenance import SkillProvenance
from orchestrator.observability.analytics.query.skill_values import (
    SkillCohort,
    SkillLevelPair,
    label_or_unknown,
    skill_cohort,
)

# Where the identity columns sit in both scans' SELECT lists, which share their
# leading six columns so one session key is read the same way off either row.
SESSION_RESUME_INDEX = 3
SESSION_ID_INDEX = 4
SESSION_ROW_INDEX = 5


def skill_session_key(row: Sequence[Any]) -> str:
    """Identify a row's logical session: resume id, then session id, then row.

    A resumed run continues the session it resumed *from*, so the
    `resume_session_id` groups a continuation with its origin; a fresh run
    keys on its own `session_id`. A row carrying neither (a CLI run that
    yielded no id) falls back to its primary key so every ID-less row stays
    its own session -- never silently merged into a single anonymous bucket.
    The primary key is stable across the window and history scans, so a
    shared ID-less row keys the same in both.
    """
    resume = row[SESSION_RESUME_INDEX]
    if isinstance(resume, str) and resume:
        return resume
    session = row[SESSION_ID_INDEX]
    if isinstance(session, str) and session:
        return session
    return f"row:{row[SESSION_ROW_INDEX]}"


@dataclass
class SessionEvidence:
    """One logical session's availability + load evidence before window end.

    `available` unions every `skills_available` set the session reported,
    and `adopted` the skills it loaded across its rows. Both hold name/level
    pairs, so a load is credited to the offer of the same provenance rather
    than to a same-named skill from another level, and both are set-based,
    so folding the same row twice (a window row is also returned by the
    history scan) never double-counts. Nothing moves a load into
    `available`: a session that reported no offered set has none.
    """

    available: set[SkillLevelPair] = field(default_factory=set)
    adopted: set[SkillLevelPair] = field(default_factory=set)

    def observe(
        self,
        *,
        available: Iterable[SkillLevelPair],
        triggered: Iterable[SkillLevelPair],
    ) -> None:
        self.available.update(available)
        self.adopted.update(triggered)

    def observe_history(
        self,
        row: Sequence[Any],
        provenance: SkillProvenance,
    ) -> None:
        """Fold one history scan row's offered set and loads into this session."""
        repo = label_or_unknown(row[0])
        levels = row[8]
        self.observe(
            available=provenance.resolve_row(repo, row[6], levels),
            triggered=provenance.resolve_row(repo, row[7], levels),
        )


@dataclass(frozen=True)
class SkillWindowRun:
    """One reporting-window `agent_exit` row's session + skill fields."""

    session_key: str
    cohort: SkillCohort
    triggered: frozenset[SkillLevelPair]
    incidental: frozenset[SkillLevelPair]


def skill_window_run(
    row: Sequence[Any],
    provenance: SkillProvenance,
) -> SkillWindowRun:
    """Project one window scan row onto its session, cohort, and skills."""
    cohort = skill_cohort(row)
    levels = row[8]
    return SkillWindowRun(
        session_key=skill_session_key(row),
        cohort=cohort,
        triggered=provenance.resolve_row(cohort[0], row[6], levels),
        incidental=provenance.resolve_row(cohort[0], row[7], levels),
    )


def skill_window_rows(
    query: ReadQuery,
    filters: WindowFilters,
    provenance: SkillProvenance,
) -> list[SkillWindowRun]:
    """Scan the finished runs the caller's window selected."""
    window_where, window_bindings = build_window_where(filters.without_events())
    clause = append_where_condition(window_where, AGENT_EXIT_CONDITION)
    rows = query.select(
        "SELECT repo, "
        "COALESCE(agent_role, 'unknown') AS role_label, "
        "COALESCE(backend, 'unknown') AS backend_label, "
        "resume_session_id, session_id, id, "
        "extras -> 'skills_triggered' AS skills_triggered, "
        "extras -> 'skills_incidental' AS skills_incidental, "
        "extras -> 'skill_levels' AS skill_levels "
        f"FROM analytics_events{clause}",
        window_bindings,
    )
    return [skill_window_run(row, provenance) for row in rows]


def skill_history_rows(
    query: ReadQuery,
    filters: WindowFilters,
) -> list[tuple]:
    """Scan every finished run of the selected repo and issue before the window ends, at any stage."""
    history_where, history_bindings = build_window_where(
        filters.historical_scope(),
    )
    clause = append_where_condition(history_where, AGENT_EXIT_CONDITION)
    return query.select(
        "SELECT repo, "
        "COALESCE(agent_role, 'unknown') AS role_label, "
        "COALESCE(backend, 'unknown') AS backend_label, "
        "resume_session_id, session_id, id, "
        "extras -> 'skills_available' AS skills_available, "
        "extras -> 'skills_triggered' AS skills_triggered, "
        "extras -> 'skill_levels' AS skill_levels "
        f"FROM analytics_events{clause}",
        history_bindings,
    )


def skill_session_evidence(
    query: ReadQuery,
    filters: WindowFilters,
    window_runs: Sequence[SkillWindowRun],
    provenance: SkillProvenance,
) -> dict[str, SessionEvidence]:
    """Gather each active session's before-window-end availability + loads.

    A window row is itself evidence observed before the end. History rows for
    sessions not seen in the window are dropped: their evidence must not leak into the aggregate.
    """
    evidence: dict[str, SessionEvidence] = {}
    for run in window_runs:
        evidence.setdefault(run.session_key, SessionEvidence()).observe(
            available=(),
            triggered=run.triggered,
        )
    for row in skill_history_rows(query, filters):
        session = evidence.get(skill_session_key(row))
        if session is not None:
            session.observe_history(row, provenance)
    return evidence
