# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which skills each repository's runs reached for, declared as a sortable table."""
from __future__ import annotations

import html

from orchestrator.observability.analytics.query.skill_models import (
    SkillTriggerMatrixRow,
)
from orchestrator.observability.dashboard.skill_trigger_table import UNKNOWN
from orchestrator.observability.dashboard.sortable_table import (
    SortableColumn,
    SortableTable,
)

_TABLE_CLASS = "orch-skillmatrix"

SKILL_MATRIX_EMPTY_MESSAGE = (
    "No catalog-backed skill matrix for this window. The matrix pairs "
    "each repo's offered-skill catalog with the skills its runs "
    "triggered; it fills in once `TRACK_SKILL_TRIGGERS` (default off) "
    "has recorded a repo skill catalog and at least one run's triggered "
    "skills."
)


def muted_zero_html(text: str) -> str:
    """The tone a quiet cell's count and rate are both drawn in."""
    return f'<span class="{_TABLE_CLASS}-zero">{text}</span>'


def skill_runs_html(row: SkillTriggerMatrixRow) -> str:
    """Draw how many runs reached for the skill, toned down when none did."""
    skill_runs = int(row.skill_runs)
    if skill_runs == 0:
        return muted_zero_html("0")
    return str(skill_runs)


def trigger_rate_html(row: SkillTriggerMatrixRow) -> str:
    """Draw the rate, toned down together with the zero it is derived from."""
    if int(row.skill_runs) == 0:
        return muted_zero_html("0%")
    rate_percentage = row.rate * 100
    return f"{rate_percentage:.0f}%"


def skill_matrix_row_html(row: SkillTriggerMatrixRow) -> str:
    """Render one cell as a row of the matrix."""
    return (
        "<tr>"
        f'<td class="strong">{html.escape(row.repo or UNKNOWN)}</td>'
        f"<td>{html.escape(row.agent_role or UNKNOWN)}</td>"
        f"<td>{html.escape(row.backend or UNKNOWN)}</td>"
        f"<td>{html.escape(row.skill or UNKNOWN)}</td>"
        f"<td>{html.escape(row.level or UNKNOWN)}</td>"
        f'<td class="r">{int(row.runs)}</td>'
        f'<td class="r">{skill_runs_html(row)}</td>'
        f'<td class="r">{trigger_rate_html(row)}</td>'
        "</tr>"
    )


def skill_matrix_default_sort_key(
    row: SkillTriggerMatrixRow,
) -> tuple[str, float]:
    """Repository ascending, then trigger rate descending within it."""
    repo = (row.repo or "").lower()
    rate = -row.rate
    return repo, rate


SKILL_MATRIX_TABLE = SortableTable(
    css_class=_TABLE_CLASS,
    sort_param="mtx_sort",
    dir_param="mtx_dir",
    columns=(
        SortableColumn("repo", "Repo", False, lambda row: (row.repo or "").lower()),
        SortableColumn("role", "Role", False, lambda row: (row.agent_role or "").lower()),
        SortableColumn("backend", "Backend", False, lambda row: (row.backend or "").lower()),
        SortableColumn("skill", "Skill", False, lambda row: (row.skill or "").lower()),
        SortableColumn("level", "Level", False, lambda row: (row.level or "").lower()),
        SortableColumn("runs", "Runs", True, lambda row: int(row.runs)),
        SortableColumn("skill_runs", "Runs with skill", True, lambda row: int(row.skill_runs)),
        SortableColumn("rate", "Trigger rate", True, lambda row: row.rate),
    ),
    numeric_keys=frozenset(("runs", "skill_runs", "rate")),
    default_sort_value=skill_matrix_default_sort_key,
    row_html=skill_matrix_row_html,
    empty_message=SKILL_MATRIX_EMPTY_MESSAGE,
)
