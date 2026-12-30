# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether an issue is live work that verification evidence may be settled for.

Evidence posted or declared current on an issue somebody has just ended or
paused is a write that ending or pausing it is there to prevent. A proof and a post are each
long enough for that to happen, so the question is asked again of the issue
read afresh (`verification_unguarded.live_issue`).
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.github.issues import issue_is_closed
from orchestrator.github.labels import hard_skip_control_label
from orchestrator.workflow.state import WorkflowLabel

_TERMINAL_LABELS = (WorkflowLabel.DONE, WorkflowLabel.REJECTED)


def stands_aside(issue: Issue, label: str | None) -> bool:
    """Whether `issue`, carrying `label`, is anything but live work.

    Closed, labelled `done` or `rejected`, held by a hard-skip control label,
    or carrying no workflow label at all. The labels and the state are lazy
    reads on an issue fetched afresh, so a caller asking of one holds this
    under its own boundary.
    """
    if label is None or label in _TERMINAL_LABELS:
        return True
    return hard_skip_control_label(issue) is not None or issue_is_closed(issue)
