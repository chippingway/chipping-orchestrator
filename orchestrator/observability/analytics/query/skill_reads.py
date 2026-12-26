# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The three reads answered from the `extras` blob the rollup does not carry.

Each one takes the `WindowFilters` it narrows by and the `ReadConnection` it
runs on, and hands the filtered window to the projection owner beside it
through the shared skeleton in `requests`, which answers an unconfigured
database and an excluded selection with an empty list.

What these three have in common is where the fact lives. A skill name, the set
a repository offered, and the count one run loaded are all recorded inside an
`agent_exit` row's `extras` JSONB, which neither the day-bucketed rollup nor
the agent-run view above the events table carries -- so all three scan
`analytics_events` directly and pin the finished-run condition themselves.

A selection that excludes `agent_exit` leaves every one of these scans
nothing to match, since each pins that event itself, so all three return
without dialing rather than running a query whose two conditions contradict.
The two capped reads pass a non-positive cap straight through, where it means
"every cell" rather than "no rows", and an omitted cap is the row limit the
aggregate owner behind each declares.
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
