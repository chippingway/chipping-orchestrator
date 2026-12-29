# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a repository offers a skill at, and the blank level that fills from it.

Why a blank level is filled, and why the adoption read fills every category
of evidence, is in the session-aware skill adoption section behind
`docs/observability.md#analytics-sink-analytics_log_path`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from orchestrator.observability.analytics.query.conditions import (
    append_where_condition,
)
from orchestrator.observability.analytics.query.execution import ReadQuery
from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.analytics.query.predicates import build_window_where
from orchestrator.observability.analytics.query.skill_values import (
    UNKNOWN_LABEL,
    SkillLevelPair,
    leveled_skills,
)

# The levels one repository classified each name it offers at.
_CatalogLevels = dict[str, frozenset[str]]


def skill_catalog_rows(
    query: ReadQuery,
    filters: WindowFilters,
) -> list[tuple]:
    """Scan the repository-level catalog records provenance is read from."""
    catalog_where, catalog_bindings = build_window_where(filters.catalog_scope())
    clause = append_where_condition(
        catalog_where,
        "event = 'repo_skill_catalog'",
    )
    return query.select(
        "SELECT repo, "
        "extras -> 'skills_available' AS skills_available, "
        "extras -> 'skill_levels' AS skill_levels "
        f"FROM analytics_events{clause}",
        catalog_bindings,
    )


def skill_catalog(rows: Sequence[tuple]) -> dict[str, set[SkillLevelPair]]:
    """Union every name a repository's catalog records classified into one set."""
    catalog: dict[str, set[SkillLevelPair]] = {}
    for row in rows:
        offered = catalog.setdefault(str(row[0]), set())
        offered.update(
            pair for pair in leveled_skills(row[1], row[2])
            if pair[1] != UNKNOWN_LABEL
        )
    return catalog


def _levels_by_name(offered: Iterable[SkillLevelPair]) -> _CatalogLevels:
    """Group one repository's offered pairs by the name each classifies."""
    by_name: dict[str, set[str]] = {}
    for skill, level in offered:
        by_name.setdefault(skill, set()).add(level)
    return {name: frozenset(levels) for name, levels in by_name.items()}


@dataclass(frozen=True)
class SkillProvenance:
    """What each repository's catalog offers, indexed both ways it is asked.

    `offered` answers the padding question -- which definitions a repository
    puts on offer -- and `levels` the resolution one, narrowing a name to the
    levels that repository classified it at so a load carrying none can be
    filed under the single candidate when there is exactly one.
    """

    offered: dict[str, frozenset[SkillLevelPair]] = field(default_factory=dict)
    levels: dict[str, _CatalogLevels] = field(default_factory=dict)

    @classmethod
    def from_catalog(
        cls,
        catalog: Mapping[str, set[SkillLevelPair]],
    ) -> SkillProvenance:
        """Index one repository-to-offered-set catalog by name as well."""
        return cls(
            offered={
                repo: frozenset(pairs) for repo, pairs in catalog.items()
            },
            levels={
                repo: _levels_by_name(pairs) for repo, pairs in catalog.items()
            },
        )

    def offers(self, repo: str) -> frozenset[SkillLevelPair]:
        """The definitions a repository's catalog put on offer."""
        return self.offered.get(repo, frozenset())

    def resolve_level(self, repo: str, skill: str, level: str) -> str:
        """Fill one unclassified level from the repository's catalog.

        An explicit level is returned untouched, since what the run itself
        observed outranks a repository-wide inference. An unclassified one
        takes the catalog's level for that name only where the repository
        offers the name at exactly one -- a name it never offered, or one it
        offers at two levels, stays `unknown`, which is a cell an operator
        can still look up rather than a guess between two definitions.
        """
        if level != UNKNOWN_LABEL:
            return level
        candidates = self.levels.get(repo, {}).get(skill, frozenset())
        if len(candidates) != 1:
            return level
        return next(iter(candidates))

    def resolve(
        self,
        repo: str,
        loaded: Iterable[SkillLevelPair],
    ) -> frozenset[SkillLevelPair]:
        """Resolve every pair one row reported against the repository."""
        return frozenset(
            (skill, self.resolve_level(repo, skill, level))
            for skill, level in loaded
        )

    def resolve_row(
        self,
        repo: str,
        raw_names: Any,
        raw_levels: Any,
    ) -> frozenset[SkillLevelPair]:
        """Pair one row's names with their levels, resolving the blanks."""
        return self.resolve(repo, leveled_skills(raw_names, raw_levels))


def repo_skill_provenance(
    query: ReadQuery,
    filters: WindowFilters,
) -> SkillProvenance:
    """Scan the catalog records and index what each repository offers."""
    return SkillProvenance.from_catalog(
        skill_catalog(skill_catalog_rows(query, filters)),
    )
