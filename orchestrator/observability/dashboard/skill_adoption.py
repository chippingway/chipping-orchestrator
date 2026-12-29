# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many sessions loaded each skill they were offered, declared as a sortable table.

Its naming columns order case-insensitively, so a repository or skill the sink
capitalized two ways does not split into two runs of rows.
"""
from __future__ import annotations

import html

from orchestrator.observability.analytics.query.skill_models import (
    SkillAdoptionRow,
)
from orchestrator.observability.dashboard.skill_trigger_table import UNKNOWN
from orchestrator.observability.dashboard.sortable_table import (
    SortableColumn,
    SortableTable,
)

_TABLE_CLASS = "orch-skilladopt"

SKILL_ADOPTION_EMPTY_MESSAGE = (
    "No per-session skill adoption for this window. The table counts, per "
    "logical agent session, how many had each skill available and how many "
    "loaded it; it fills in once `TRACK_SKILL_TRIGGERS` (default off) has "
    "recorded at least one session's available and loaded skills."
)


def muted_zero_html(text: str) -> str:
    """The tone a quiet count and an undefined or zero rate are drawn in."""
    return f'<span class="{_TABLE_CLASS}-zero">{text}</span>'


def adoption_count_html(count: int) -> str:
    """Draw one count, toned down when there is nothing to report."""
    if count == 0:
        return muted_zero_html("0")
    return str(count)


def adoption_rate_html(row: SkillAdoptionRow) -> str:
    """Draw the rate, distinguishing an undefined one from a real zero."""
    if row.sessions == 0:
        return muted_zero_html("—")
    if row.adopted == 0:
        return muted_zero_html("0%")
    rate_percentage = row.adoption_rate * 100
    return f"{rate_percentage:.0f}%"


def skill_adoption_row_html(row: SkillAdoptionRow) -> str:
    """Render one cell as a row of the adoption table."""
    return (
        "<tr>"
        f'<td class="strong">{html.escape(row.repo or UNKNOWN)}</td>'
        f"<td>{html.escape(row.agent_role or UNKNOWN)}</td>"
        f"<td>{html.escape(row.backend or UNKNOWN)}</td>"
        f"<td>{html.escape(row.skill or UNKNOWN)}</td>"
        f"<td>{html.escape(row.level or UNKNOWN)}</td>"
        f'<td class="r">{adoption_count_html(int(row.sessions))}</td>'
        f'<td class="r">{adoption_count_html(int(row.adopted))}</td>'
        f'<td class="r">{adoption_rate_html(row)}</td>'
        f'<td class="r">{adoption_count_html(int(row.load_rows))}</td>'
        f'<td class="r">{adoption_count_html(int(row.incidental))}</td>'
        "</tr>"
    )


def skill_adoption_default_sort_key(
    row: SkillAdoptionRow,
) -> tuple[str, float]:
    """Repository ascending, then adoption rate descending within it."""
    repo = (row.repo or "").lower()
    rate = -row.adoption_rate
    return repo, rate


SKILL_ADOPTION_TABLE = SortableTable(
    css_class=_TABLE_CLASS,
    sort_param="adopt_sort",
    dir_param="adopt_dir",
    columns=(
        SortableColumn("repo", "Repo", False, lambda row: (row.repo or "").lower()),
        SortableColumn("role", "Role", False, lambda row: (row.agent_role or "").lower()),
        SortableColumn("backend", "Backend", False, lambda row: (row.backend or "").lower()),
        SortableColumn("skill", "Skill", False, lambda row: (row.skill or "").lower()),
        SortableColumn("level", "Level", False, lambda row: (row.level or "").lower()),
        SortableColumn("sessions", "Sessions", True, lambda row: int(row.sessions)),
        SortableColumn("adopted", "Sessions using skill", True, lambda row: int(row.adopted)),
        SortableColumn("rate", "Adoption rate", True, lambda row: row.adoption_rate),
        SortableColumn("loads", "Invocation loads", True, lambda row: int(row.load_rows)),
        SortableColumn("incidental", "Incidental references", True, lambda row: int(row.incidental)),
    ),
    numeric_keys=frozenset(
        ("sessions", "adopted", "rate", "loads", "incidental"),
    ),
    default_sort_value=skill_adoption_default_sort_key,
    row_html=skill_adoption_row_html,
    empty_message=SKILL_ADOPTION_EMPTY_MESSAGE,
)
