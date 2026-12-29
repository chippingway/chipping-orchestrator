# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The cells a skill's reach is reported in, and the share each one derives.

Every row here pairs a numerator with the count it is read against, and
derives the share itself rather than leaving a page to divide -- each
guarded against a zero denominator, so a cell that exists only for its
diagnostics still renders. The floor they share is the same one the recorder
writes under: with `TRACK_SKILL_TRIGGERS` off no `agent_exit` carries a skill key,
so a `0` here cannot separate a quiet cohort from an untracked one.

The two per-skill cells carry the source level they were filed under beside the
skill itself. The `unknown` an unclassified one falls back to is spelled
literally here rather than shared with the readers that resolve it, because a
result model is a plain dataclass a page imports without paying for the query
owners behind it.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SkillTriggerRateRow:
    """Per-`(agent_role, backend)` skill-trigger aggregate over agent runs.

    `runs` is every `agent_exit` row in the group; `skill_runs`
    is how many of those carried a `skills_triggered` key; `total_triggers`
    sums `skills_triggered_count` so a run that pulled `develop` three
    times weighs more than one clean trigger.
    """

    agent_role: str
    backend: str
    runs: int
    skill_runs: int = 0
    total_triggers: int = 0

    @property
    def rate(self) -> float:
        """Share of runs in the group that triggered >=1 skill (0.0-1.0)."""
        return self.skill_runs / self.runs if self.runs else float(0)


@dataclass(frozen=True)
class SkillTriggerMatrixRow:
    """One `(repo, skill, level, agent_role, backend)` cell of the matrix.

    `skill_runs` counts how many runs in the cell *contained* the skill
    (one per run per distinct name in its `skills_triggered` list), not
    the total number of invocations -- a run that pulled `develop` three
    times still weighs one here. Zero is a skill on offer that no run of the cohort is recorded loading.
    `runs` is the total number of `agent_exit` runs in the cell's
    `(repo, agent_role, backend)` cohort (every run, whether or not it
    fired this skill). `level` is the source level `skill_provenance` files the skill under.
    """

    repo: str
    skill: str
    agent_role: str
    backend: str
    level: str = "unknown"
    runs: int = 0
    skill_runs: int = 0

    @property
    def rate(self) -> float:
        """Share of the cell's cohort runs that fired this skill (0.0-1.0)."""
        return self.skill_runs / self.runs if self.runs else float(0)


@dataclass(frozen=True)
class SkillAdoptionRow:
    """One `(repo, skill, level, agent_role, backend)` cell of skill
    adoption aggregated by logical agent session rather than by raw run.

    `sessions` is the denominator: how many logical sessions in the
    cohort had this skill *available*, which is only ever a session whose
    reported `skills_available` set listed it. `adopted` is the numerator: how many of the
    offered sessions actually loaded the skill, counted once per session
    no matter how many runs reached for it.

    `invocations`, `load_rows`, and `incidental` are explicitly
    window-scoped diagnostics -- they count only the reporting-window
    `agent_exit` rows, not the earlier ones `sessions` and `adopted` also read. `invocations` is the
    cohort's window run count, whether or not a run loaded this skill;
    `load_rows` counts the runs that loaded it and `incidental` the runs that
    made a path-only reference to its `SKILL.md`, a run that did both counting in both.
    `level` is filed as in `SkillTriggerMatrixRow`.
    """

    repo: str
    skill: str
    agent_role: str
    backend: str
    level: str = "unknown"
    sessions: int = 0
    adopted: int = 0
    invocations: int = 0
    load_rows: int = 0
    incidental: int = 0

    @property
    def adoption_rate(self) -> float:
        """Share of the cell's available sessions that loaded the skill, 0.0 where no session had it available."""
        return self.adopted / self.sessions if self.sessions else float(0)
