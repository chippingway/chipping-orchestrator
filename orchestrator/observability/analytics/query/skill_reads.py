# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The three skill reads, answered from the `extras` blob the rollup does not carry.

What the two capped reads make of their `limit` is in the read-model section behind
`docs/observability.md#read-model-orchestratorobservabilityanalyticsquery`.
"""

from __future__ import annotations

from orchestrator.observability.analytics.query.conditions import agent_event_excluded
from orchestrator.observability.analytics.query.filters import UNFILTERED, WindowFilters
from orchestrator.observability.analytics.query.requests import CONFIGURED, ReadConnection, answer_read
from orchestrator.observability.analytics.query.skill_adoption import (
    SKILL_ADOPTION_ROW_LIMIT,
    skill_adoption_rows,
)
from orchestrator.observability.analytics.query.skill_matrices import (
    SKILL_MATRIX_ROW_LIMIT,
    skill_trigger_matrix_rows,
)
from orchestrator.observability.analytics.query.skill_models import (
    SkillAdoptionRow,
    SkillTriggerMatrixRow,
    SkillTriggerRateRow,
)
from orchestrator.observability.analytics.query.skill_trigger_rates import (
    skill_trigger_rate_rows,
)


def get_skill_trigger_rates(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
) -> list[SkillTriggerRateRow]:
    """Return skill-trigger rates grouped by agent role and backend."""
    return answer_read(
        connection,
        [],
        lambda query: skill_trigger_rate_rows(query, filters),
        excluded=agent_event_excluded(filters.events),
    )


def get_skill_trigger_matrix(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
    limit: int = SKILL_MATRIX_ROW_LIMIT,
) -> list[SkillTriggerMatrixRow]:
    """Return per-skill trigger cells for each repository cohort."""
    return answer_read(
        connection,
        [],
        lambda query: skill_trigger_matrix_rows(query, filters, limit),
        excluded=agent_event_excluded(filters.events),
    )


def get_skill_adoption(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
    limit: int = SKILL_ADOPTION_ROW_LIMIT,
) -> list[SkillAdoptionRow]:
    """Return per-session skill adoption cells for each repository cohort."""
    return answer_read(
        connection,
        [],
        lambda query: skill_adoption_rows(query, filters, limit),
        excluded=agent_event_excluded(filters.events),
    )
