# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Define the workflow and control label strings and their namespace boundary.

What each label means, and which sinks take the stage name in its place, are in
`docs/state-machine.md#workflow-labels`.
"""
from __future__ import annotations

from enum import StrEnum

_LABEL_NAMESPACE = "workflow:"


class WorkflowLabel(StrEnum):
    """Workflow states whose values are the GitHub label strings."""

    DECOMPOSING = "workflow:decomposing"
    READY = "workflow:ready"
    BLOCKED = "workflow:blocked"
    UMBRELLA = "workflow:umbrella"
    IMPLEMENTING = "workflow:implementing"
    VALIDATING = "workflow:validating"
    DOCUMENTING = "workflow:documenting"
    IN_REVIEW = "in_review"
    FIXING = "workflow:fixing"
    RESOLVING_CONFLICT = "workflow:resolving_conflict"
    QUESTION = "question"
    DISCUSSION = "discussion"
    DONE = "done"
    REJECTED = "rejected"


class ControlLabel(StrEnum):
    """Modifiers that coexist with a workflow state.

    These values gate processing, or mark a pull request, while leaving the
    underlying ``WorkflowLabel`` intact. They never enter the workflow
    transition table.
    """

    BACKLOG = "backlog"
    PAUSED = "paused"
    COMMUNITY_CONTRIBUTION = "workflow:community_contribution"


def stage_name(label: str | WorkflowLabel | None) -> str | None:
    """Return the bare tag a workflow label names its state by, or None for no label."""
    if label is None:
        return None
    return str(label).removeprefix(_LABEL_NAMESPACE)
