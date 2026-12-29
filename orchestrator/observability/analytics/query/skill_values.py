# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The cell a skill fact is filed under, and the payload it is read from.

A name array collapses to a list of strings and a name-to-level map to a dict of them, with a payload
`decoded_json` returns in another shape collapsing to an empty one, because one such `extras`
payload must not take a whole window's aggregate down with it.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, NamedTuple

from orchestrator.observability.analytics.query.raw_values import decoded_json

# The cohort a cell is counted against, and the name/level pair one row
# reported a skill as.
SkillCohort = tuple[str, str, str]
SkillLevelPair = tuple[str, str]

# What an unrecorded grouping label and an unclassified skill both read as.
# One spelling for both because a page groups and sorts them the same way.
UNKNOWN_LABEL = "unknown"


class SkillCell(NamedTuple):
    """One cohort, and the skill definition counted inside it."""

    repo: str
    agent_role: str
    backend: str
    skill: str
    level: str

    @property
    def cohort(self) -> SkillCohort:
        """The triple whose run count this cell reads against."""
        return (self.repo, self.agent_role, self.backend)


def as_skill_names(raw: Any) -> list[str]:
    """Coerce a JSONB skill-name array column into a list of strings.

    ``None`` (the absent-key result of ``extras -> 'skills_...'``), a payload `decoded_json` returns as no
    list, or a non-string element collapses to an empty list / is skipped.
    """
    decoded = decoded_json(raw)
    if not isinstance(decoded, (list, tuple)):
        return []
    return [name for name in decoded if isinstance(name, str)]


def as_skill_levels(raw: Any) -> dict[str, str]:
    """Coerce a JSONB name-to-source-level object into a string mapping.

    The map half of the same blob `as_skill_names` reads the array half
    of, and tolerant the same way: an absent key, a payload `decoded_json` returns as no
    object, or an entry either half of which is not a string yields
    nothing. A non-string level is dropped rather than
    carried, since an ordering that compares it against the levels beside
    it is what would raise.
    """
    decoded = decoded_json(raw)
    if not isinstance(decoded, dict):
        return {}
    return {
        name: level
        for name, level in decoded.items()
        if isinstance(name, str) and isinstance(level, str)
    }


def leveled_skills(raw_names: Any, raw_levels: Any) -> frozenset[SkillLevelPair]:
    """Pair every recorded skill name with the level that defined it.

    The names decide which pairs exist and the map only classifies them, so
    a level recorded for a name the row never listed contributes no cell. A
    name the map leaves out reads `unknown`.
    """
    levels = as_skill_levels(raw_levels)
    return frozenset(
        (name, levels.get(name, UNKNOWN_LABEL))
        for name in as_skill_names(raw_names)
    )


def label_or_unknown(raw: Any) -> str:
    """Read one grouping label, bucketing an unrecorded one under `unknown`."""
    if raw is None:
        return UNKNOWN_LABEL
    return str(raw)


def skill_cohort(row: Sequence[Any]) -> SkillCohort:
    """Normalize one row's repository, role, and backend cohort.

    A run that recorded neither label is still a cohort, under `unknown`.
    """
    return (
        label_or_unknown(row[0]),
        label_or_unknown(row[1]),
        label_or_unknown(row[2]),
    )
