# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which skills each repository's runs reached for, declared as a sortable table.

The matrix pairs a repository's offered-skill catalog with the skills its runs
actually triggered. Everything a click moves is the shared sortable table's;
what is declared here is what this table reads and says.

Its eight columns are five naming ones, ordered case-insensitively because a
repository or skill an operator reads as one name should not split into two
runs of rows over how the sink happened to capitalize it, and three counts,
ordered as numbers so `10` lands above `9` rather than beside `1`. The source
level a skill was defined at is one of the naming columns rather than a
qualifier on the name beside it, because it is what separates two rows a name
alone would read as one: a cell for the definition a repository checks in and
one for a same-named skill a run loaded from another level are different
definitions with different trigger counts, and ordering by it gathers every
definition from one level together.

Its headings write `mtx_sort` and `mtx_dir`, prefixed so the adoption table
beneath it can carry its own selection in the same URL. A matrix nobody sorted
opens on repository ascending, then trigger rate descending, so each
repository's rows lead with the skills its runs actually reached for while the
repositories themselves stay in an order an operator can scan.

A cell pairs one `(repo, role, backend, skill, level)` cohort with how many of
its runs reached for that skill, and the reason the panel exists is the cohort
that reached for it on none of them: the skill is in the repository's catalog
and the cohort ran, so an explicit zero is the answer an operator came for.
That zero is toned down rather than dropped, and its derived rate is toned with
it, so a row an operator is scanning past reads as quiet in both columns at
once while the cohort's own run total stays a plain number -- it is the
denominator the zero is read against, not part of the finding. The rate is
rounded to whole points, since the column is compared down the table rather
than read off a single row. A category the sink recorded nothing for --
including a level neither the run nor its repository's catalog settles -- is
labelled through the same `unknown` the aggregate panel reads a missing role or
backend under, so the tables bucket an empty category the same way. Every
naming column arrives off the sink rather than out of this repository, so all
five are escaped into the markup a browser is asked to interpret.

The matrix has two ways of being empty and only one of them is worth a table.
A window that produced no cells at all has no catalog to pair anything with,
so it renders the notice instead: the message names the opt-in switch, because
a quiet panel on a page opened to find out what ran would otherwise read as a
bug rather than as tracking nobody turned on. A window that produced cells
always renders the table, however quiet the cells are, since an
offered-but-never-triggered skill is the finding rather than a row to drop.
"""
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
