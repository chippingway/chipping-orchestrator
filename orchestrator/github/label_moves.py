# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The workflow relabel that names only the labels it moves.

What it keeps that `issues.set_workflow_label` would write away, and who
relabels through it, is in
`docs/state-machine.md#typed-states-and-the-transition-guard` ("Typed states
and the transition guard").

The label is added before any is taken off, so an interrupted move leaves the
issue carrying both rather than none, which reads as an issue nobody picked up.
"""
from __future__ import annotations

import logging
from typing import Any

from github import GithubException
from github.Issue import Issue

from orchestrator import config
from orchestrator.github import issues as _issues
from orchestrator.workflow import (
    label_reading as _label_reading,
    state as _workflow_state,
    transition_guard as _transition_guard,
)

log = logging.getLogger("orchestrator.github")

# How GitHub answers the removal of a label the issue no longer carries.
_NOT_FOUND = 404


def move_workflow_label(client: Any, issue: Issue, new_label: str) -> None:
    """Put `issue` on `new_label`, adding it and then taking off the workflow labels it replaces, one by one.

    The labels taken off are the current workflow labels the reading `issue`
    carries; every other label stays, applied before that reading or after
    it. A new label that is not canonical raises before the issue's labels are
    read, and an edge the graph refuses under `enforce` raises behind that read
    and before any label is added or taken off.
    """
    new_workflow_label = _label_reading.coerce_workflow_label(new_label)
    _transition_guard.guard_transition(
        client.workflow_label(issue), new_workflow_label, config.WORKFLOW_TRANSITION_GUARD,
    )
    label_names = [issue_label.name for issue_label in issue.labels]
    replaced = _label_reading.replaced_label_names(label_names) - {new_workflow_label}
    issue.add_to_labels(str(new_workflow_label))
    for name in sorted(replaced):
        _taken_off(issue, name)
    kept = [carried for carried in label_names if carried not in replaced and carried != new_workflow_label]
    _issues._cache_written_labels(issue, [*kept, new_workflow_label])
    client._emit_stage_enter(issue, _workflow_state.stage_name(new_workflow_label))


def _taken_off(issue: Issue, name: str) -> None:
    """Take one label off the issue, a label somebody took off first answering as gone.

    GitHub answers that removal 404 with a message of its own ("Label does
    not exist") rather than the one PyGithub types as an unknown object, so
    the status is what is read. Any other refusal raises.
    """
    try:
        issue.remove_from_labels(name)
    except GithubException as refused:
        if refused.status != _NOT_FOUND:
            raise
        log.info("issue=#%s no longer carried %r when its relabel took it off", issue.number, name)


class GitHubLabelMoveMixin(_issues.GitHubIssueMixin):
    """The relabel that keeps every label it does not move, a link in the issue chain beside the whole-set write."""

    move_workflow_label = move_workflow_label
