# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The card a window's skill adoption is reported in, and what folds under it.

What each section, notice, and caption says is the "Skill adoption" entry of the body
layout behind `docs/observability.md#dashboard-orchestratorappsanalytics_dashboardpy`.
"""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any, NamedTuple

from orchestrator.observability.analytics.query.skill_models import (
    SkillAdoptionRow,
    SkillTriggerMatrixRow,
    SkillTriggerRateRow,
)
from orchestrator.observability.dashboard import sortable_table
from orchestrator.observability.dashboard.card_html import card_header_html
from orchestrator.observability.dashboard.skill_adoption import (
    SKILL_ADOPTION_TABLE,
)
from orchestrator.observability.dashboard.skill_matrix import (
    SKILL_MATRIX_TABLE,
)
from orchestrator.observability.dashboard.skill_trigger_table import (
    skill_triggers_html,
)

# The three levels a definition is filed under, in the order one shadows
# another, each with the section it is reported in. A label names the source
# rather than the level alone, since `user` and `harness` say little on their
# own about where the definition was read from.
_LEVEL_SECTIONS = (
    ("project", "Project-level skills · defined in the repository"),
    ("user", "User-level skills · installed for the operator"),
    ("harness", "Harness-level skills · built into the CLI"),
)

_UNCLASSIFIED_LABEL = "Unclassified skills · no source level recorded"

_CLASSIFIED_LEVELS = frozenset(section[0] for section in _LEVEL_SECTIONS)


class _LevelSection(NamedTuple):
    """One section the adoption cells are split across."""

    label: str
    rows: list[SkillAdoptionRow]
    empty_message: str


def render_skill_adoption(
    *,
    st: Any,
    skill_adoption_rows: Sequence[SkillAdoptionRow],
    skill_rows: Sequence[SkillTriggerRateRow],
    skill_matrix_rows: Sequence[SkillTriggerMatrixRow],
) -> None:
    """Render invocation diagnostics and per-level session adoption."""
    with st.container(border=True):
        st.markdown(
            card_header_html(
                "Skill adoption",
                "Share of agent sessions that loaded each available skill, "
                "by repo, role, and backend (requires TRACK_SKILL_TRIGGERS)",
            ),
            unsafe_allow_html=True,
        )
        if not skill_rows:
            st.info("No `agent_exit` rows match the current filters.")
            return
        render_skill_invocation_diagnostics(
            st=st,
            skill_rows=skill_rows,
            skill_matrix_rows=skill_matrix_rows,
            tracking_confirmed=bool(skill_adoption_rows),
        )
        render_skill_adoption_levels(
            st=st,
            skill_adoption_rows=skill_adoption_rows,
        )
        caption = skill_adoption_zero_caption(skill_adoption_rows)
        if caption is not None:
            st.caption(caption)


def render_skill_adoption_levels(
    *,
    st: Any,
    skill_adoption_rows: Sequence[SkillAdoptionRow],
) -> None:
    """Draw each source level's adoption cells in a collapsed section; with no cell at all, the table's notice once."""
    if not skill_adoption_rows:
        st.markdown(
            sortable_table.table_html(SKILL_ADOPTION_TABLE, ()),
            unsafe_allow_html=True,
        )
        return
    sort_key, descending = sortable_table.parse_sort(
        SKILL_ADOPTION_TABLE, st.query_params,
    )
    for section in _level_sections(skill_adoption_rows):
        with st.expander(section.label, expanded=False):
            st.markdown(
                sortable_table.table_html(
                    SKILL_ADOPTION_TABLE,
                    section.rows,
                    sort_key=sort_key,
                    descending=descending,
                    empty_message=section.empty_message,
                ),
                unsafe_allow_html=True,
            )


def _level_sections(
    skill_adoption_rows: Sequence[SkillAdoptionRow],
) -> Iterator[_LevelSection]:
    """Split the cells into the sections they are reported across."""
    for level, label in _LEVEL_SECTIONS:
        yield _LevelSection(
            label,
            [row for row in skill_adoption_rows if row.level == level],
            f"No {level}-level skill was recorded in this window.",
        )
    unclassified = [
        row
        for row in skill_adoption_rows
        if row.level not in _CLASSIFIED_LEVELS
    ]
    if unclassified:
        yield _LevelSection(
            _UNCLASSIFIED_LABEL,
            unclassified,
            "No unclassified skill was recorded in this window.",
        )


def skill_adoption_zero_caption(
    skill_adoption_rows: Sequence[SkillAdoptionRow],
) -> str | None:
    """Return a neutral caption for a genuine zero-adoption window."""
    if not skill_adoption_rows:
        return None
    if any(row.adopted for row in skill_adoption_rows):
        return None
    if any(row.sessions for row in skill_adoption_rows):
        return (
            "Skills were available to sessions this window but none loaded "
            "one -- a genuine 0% adoption, not missing tracking."
        )
    return skill_adoption_evidence_caption(skill_adoption_rows)


def skill_adoption_evidence_caption(
    skill_adoption_rows: Sequence[SkillAdoptionRow],
) -> str:
    """Name the evidence a window with no reported availability carries."""
    loaded = any(row.load_rows for row in skill_adoption_rows)
    incidental = any(row.incidental for row in skill_adoption_rows)
    if loaded and incidental:
        return (
            "Skills were loaded and referenced incidentally this window, but "
            "no session reported one available to adopt."
        )
    if loaded:
        return (
            "Skills were loaded this window, but no session reported one "
            "available to adopt."
        )
    return (
        "Only incidental skill references were recorded this window; no "
        "session reported a skill available to adopt."
    )


def render_skill_invocation_diagnostics(
    *,
    st: Any,
    skill_rows: Sequence[SkillTriggerRateRow],
    skill_matrix_rows: Sequence[SkillTriggerMatrixRow],
    tracking_confirmed: bool = False,
) -> None:
    """Render per-run skill diagnostics in a collapsed expander."""
    with st.expander(
        "Invocation-level diagnostics · per-run skill triggers",
        expanded=False,
    ):
        st.markdown(skill_triggers_html(skill_rows), unsafe_allow_html=True)
        if not any(row.skill_runs for row in skill_rows):
            if tracking_confirmed:
                st.caption("No agent run triggered a skill in this window.")
            else:
                st.caption(
                    "No skill triggers recorded in this window. Enable "
                    "`TRACK_SKILL_TRIGGERS` (default off) so "
                    "`record_agent_exit` records which skills each run pulls."
                )
        matrix_sort_key, matrix_sort_desc = sortable_table.parse_sort(
            SKILL_MATRIX_TABLE, st.query_params,
        )
        st.markdown(
            sortable_table.table_html(
                SKILL_MATRIX_TABLE,
                skill_matrix_rows,
                sort_key=matrix_sort_key,
                descending=matrix_sort_desc,
            ),
            unsafe_allow_html=True,
        )
