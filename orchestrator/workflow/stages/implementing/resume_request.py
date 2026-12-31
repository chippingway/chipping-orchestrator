# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one dev resume asks for, frozen before the run is built.

Its options are named fields rather than a keyword blob, so a mistyped one
fails where the request is built instead of quietly resuming without, say, the
completion road its caller froze. The split rationale a fresh spawn is
re-grounded with is no field of it: it is read off the pinned state the request
carries, so no caller can hand a replacement session residual scope the record
does not hold.
"""
from __future__ import annotations

from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.observability.analytics.observations.assessments import DeliveredFindings
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow import state as _workflow_state
from orchestrator.workflow.engine import (
    decomposition_prompts as _decomposition_prompts,
    delivery_records as _delivery_records,
)
from orchestrator.workflow.engine.run_charge_state import OwedLaunch
from orchestrator.workflow.stages.implementing import (
    completion_roads as _roads,
    state as _state,
)


@dataclass(frozen=True)
class _DevResumeRequest:
    gh: GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    state: PinnedState
    followup_text: str
    stage: str | None = None
    # Whether `followup_text` already lists the tracked repositories, as a
    # documentation prompt does, so a fresh spawn's preamble does not list
    # them a second time.
    followup_has_tracked_repos: bool = False
    # The requirements delivered with the followup. A bare retry resumes
    # its transcript and carries only the context for a replacement session.
    delivery: _delivery_records.PromptDeliverySnapshot | None = None
    regrounding: _delivery_records.IssuePromptDelivery | None = None
    # The launch the resume is, where a handed change request's developer is
    # owed exactly one; None for every other resume.
    owed: OwedLaunch | None = None
    # The road a report-producing caller froze before the launch, on which the
    # coordinator captures an eligible return. None captures nothing.
    completion: _roads.CompletionRoad | None = None
    # Current requirements to put ahead of the followup on an existing session.
    # A fresh session receives its issue context in the respawn preamble.
    resume_context: str = ""
    # The reviewer's change request the followup delivers, carried by every
    # prompt the resume builds so its road asks each attempt to score its items.
    findings: DeliveredFindings | None = None

    @property
    def fresh_delivery(self) -> _delivery_records.IssuePromptDelivery | None:
        if self.regrounding is not None:
            return self.regrounding
        return self.delivery if isinstance(self.delivery, _delivery_records.IssuePromptDelivery) else None

    @property
    def resumed_requirements(self) -> str | None:
        if self.delivery is not None:
            return self.delivery.requirements_revision
        if self.completion is not None:
            return self.completion.handoff.requirements_revision or None
        baseline = self.state.get(_pinned_keys.USER_CONTENT_HASH)
        return baseline if isinstance(baseline, str) else None

    @property
    def resolved_stage(self) -> str:
        """Name the stage every record this run emits is attributed to.

        An explicit override wins, so the attribution does not rest on which
        ``Issue`` object reached the resume: one a relabel did not go through
        reports the stage the run just left. Otherwise the label the issue
        carries names it -- by its bare tag, which is what the audit,
        analytics, and trajectory records key on. An issue with no label is
        attributed to `implementing`.
        """
        return (
            self.stage
            or _workflow_state.stage_name(self.gh.workflow_label(self.issue))
            or _state._IMPLEMENTING_STAGE
        )

    @property
    def split_rationale(self) -> str | None:
        """The split rationale a fresh spawn is re-grounded with, read off `state`; None where it is handed none."""
        return _decomposition_prompts._handed_split_rationale(self.state)
