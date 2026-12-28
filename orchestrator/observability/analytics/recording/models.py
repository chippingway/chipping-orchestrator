# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Typed recording requests the recorders are handed.

One owner for what a recorder is asked to write and what it carries while
writing it: the fields a human-park record and a repo skill-catalog record
carry, the inputs one completed tracked agent run is summarized from -- the
observation-only launch facts a Codex run's trajectory request collection
needs among them -- and the two optional groups an `agent_exit` folds in when
the run offered them.

A park and a catalog record rename nothing, so each request declares the
record's own extras as its fields, in the order the record carries them: what
a caller builds is already what is written, and the field list stays free to
grow without a producer's other fields moving. Both are keyword-only, and a
caller naming a field the request does not declare is refused at construction
with the `TypeError` any dataclass raises.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from orchestrator.agents.models import AgentResult
    from orchestrator.observability.analytics.trajectories.codex_launch import LaunchObservation


@dataclass(frozen=True, kw_only=True)
class ParkAwaitingHumanFields:
    """One `park_awaiting_human` record's classified reason, bare stage tag, and correlation fields.

    Every field but `repo` and `issue` is optional and left off the record while None. It declares no input for
    comments, prompts, report bodies, command output, or secrets.
    """

    repo: str
    issue: int
    stage: str | None = None
    reason: str | None = None
    route: str | None = None
    agent_role: str | None = None
    backend: str | None = None
    agent_spec: str | None = None
    session_id: str | None = None
    resume_session_id: str | None = None
    review_round: int | None = None
    retry_count: int | None = None
    pr_number: int | None = None
    conflict_round: int | None = None
    dirty_files: int | None = None
    exit_code: int | None = None
    timed_out: bool | None = None
    sha: str | None = None
    reservation_id: str | None = None
    notice_id: int | None = None


@dataclass(frozen=True, kw_only=True)
class RepoSkillCatalogFields:
    """One repo's scanned skill catalog: where it was read, the names found, and their paths and levels.

    The two maps are left off the record while None, so an empty catalog records `skills_available: []` without an
    empty `skill_paths` or `skill_levels`.
    """

    repo: str
    base_branch: str
    remote_name: str
    skills_available: list[str]
    skill_paths: dict[str, list[str]] | None = None
    skill_levels: dict[str, str] | None = None


@dataclass(frozen=True)
class AgentExitContext:
    """Inputs that describe one completed tracked agent run.

    `launch_observation` is what the tracked spawn observed of a Codex
    process just before launching it, whatever the analytics sinks -- where
    its native session log lives and when the launch was -- and None for
    every other run: another backend's, and one whose observation failed.
    Only the request collection reads it.
    """

    repo: str
    issue: int
    stage: str
    agent_role: str
    backend: str
    agent_spec: str | None
    resume_session_id: str | None
    agent_result: AgentResult
    duration_s: float
    review_round: int | None
    retry_count: int | None
    fallback_model: str | None = None
    prompt: str | None = None
    cwd: Path | None = None
    launch_observation: LaunchObservation | None = None


@dataclass
class CodexCatalog:
    """Out-of-band capabilities missing from Codex's JSON stream.

    `available_skills` and `skill_levels` are two projections of one scan, so
    they are filled together or not at all -- a level is only ever reported
    for a name the same enumeration produced.
    """

    available_skills: list[str] | None = None
    skill_levels: dict[str, str] | None = None
    tools: list[str] | None = None


@dataclass(frozen=True)
class AgentExitSkillFields:
    """Normalized optional skill fields for an `agent_exit` event.

    `skills_evidence` maps each triggered name to why it counts as a load
    (`confirmed` / `inferred`); `skills_incidental` / `skills_incidental_count`
    carry the path-only references the run made without loading a skill.
    `skill_levels` maps each offered name to the source level that defined it
    (`project` / `user` / `harness`), and rides beside `skills_available`
    rather than reshaping it, so a reader that knows only the names array is
    unaffected. All are dropped (their key absent) when empty, so a run with
    nothing to report keeps today's record shape.
    """

    skills_triggered: list[str] | None = None
    skills_triggered_count: int | None = None
    skills_available: list[str] | None = None
    skill_levels: dict[str, str] | None = None
    skills_evidence: dict[str, str] | None = None
    skills_incidental: list[str] | None = None
    skills_incidental_count: int | None = None
