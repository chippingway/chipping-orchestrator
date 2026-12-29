# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Skill-field normalization for the records a run's exit earns.

The opt-in half of an `agent_exit`: what the skill-evidence parser reports,
turned into the optional keys the event carries. An empty field is dropped.
"""

from __future__ import annotations

from typing import NamedTuple

from orchestrator.observability.analytics import config as analytics_config, sink
from orchestrator.observability.analytics.recording.models import (
    AgentExitContext,
    AgentExitSkillFields,
    CodexCatalog,
)
from orchestrator.observability.usage import skills as usage_skills


class OfferedSkills(NamedTuple):
    """An offered-skills set and the provenance, if any, that produced it."""

    names: list[str] | None = None
    levels: dict[str, str] | None = None


def offered_skill_fields(
    parsed_available: tuple[str, ...],
    codex_catalog: CodexCatalog,
) -> OfferedSkills:
    """Pick the offered set and the provenance that belongs to it.

    A stream-parsed set carries names only -- claude's `system`/`init` frame
    reports no source directory -- so its levels stay unreported rather than
    being borrowed from a scan that did not produce those names.
    """
    if parsed_available:
        return OfferedSkills(list(parsed_available))
    return OfferedSkills(
        codex_catalog.available_skills,
        codex_catalog.skill_levels,
    )


def normalize_agent_exit_skills(
    parsed_skills: usage_skills.SkillTriggers,
    codex_catalog: CodexCatalog,
) -> AgentExitSkillFields:
    """Convert parser output into optional event fields."""
    skills_triggered = list(parsed_skills.triggered) or None
    skills_triggered_count = sum(parsed_skills.trigger_counts.values()) if skills_triggered else None
    offered = offered_skill_fields(parsed_skills.available, codex_catalog)
    skills_incidental = list(parsed_skills.incidental) or None
    skills_incidental_count = sum(parsed_skills.incidental_counts.values()) if skills_incidental else None
    return AgentExitSkillFields(
        skills_triggered=skills_triggered,
        skills_triggered_count=skills_triggered_count,
        skills_available=offered.names,
        skill_levels=offered.levels,
        skills_evidence=dict(parsed_skills.evidence) or None,
        skills_incidental=skills_incidental,
        skills_incidental_count=skills_incidental_count,
    )


def read_agent_exit_skills(
    context: AgentExitContext,
    codex_catalog: CodexCatalog,
) -> AgentExitSkillFields:
    """Parse and normalize skill fields for an enabled run."""
    parsed_skills = usage_skills.parse_agent_skills(
        context.backend,
        context.agent_result.stdout,
    )
    return normalize_agent_exit_skills(parsed_skills, codex_catalog)


def parse_agent_exit_skills(
    context: AgentExitContext,
    codex_catalog: CodexCatalog,
) -> AgentExitSkillFields:
    """Parse opt-in skill fields without risking the baseline event."""
    if not analytics_config.live_settings().track_skill_triggers:
        return AgentExitSkillFields()
    try:
        return read_agent_exit_skills(context, codex_catalog)
    except Exception:  # noqa: BLE001 - the opt-in fields are dropped, never the baseline record
        sink.log.exception(
            "issue=#%d analytics: parse_agent_skills(%s) failed; emitting record without skill fields",
            context.issue,
            context.backend,
        )
        return AgentExitSkillFields()
