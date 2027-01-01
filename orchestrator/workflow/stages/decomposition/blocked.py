# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The `blocked` poll of a parent waiting on its children, and the `ready` handler.

The poll compares no requirements, the parent's or a child's: an edit made while
an issue waits is the `ready` decision's to compare.

What the poll parks, releases, settles, and completes is in
`docs/state-machine.md#_handle_blocked-label-workflowblocked`, and what `ready` decides in
`docs/state-machine.md#_handle_ready-label-workflowready--workflowimplementing`.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.github.labels import hard_skip_control_label
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    guards as _guards,
    record_admission as _record_admission,
    retiring_cycles as _retiring_cycles,
)
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.stages.decomposition import (
    activation as _activation,
    late_cleanup as _late_cleanup,
    late_close_observation as _late_close_observation,
    parents as _parents,
    ready as _ready,
    state as _state,
    umbrella as _umbrella,
    umbrella_terminal as _umbrella_terminal,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


def _handle_ready(gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue) -> None:
    """Hand the issue's pinned record, read here and held to admission, to the `ready` decision."""
    _ready.enters(gh, spec, issue, _record_admission.admitted_state(gh, issue))


def _handle_empty_blocked_parent(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> None:
    if state.get(_state._PARENT_NUMBER) or state.get(_pinned_keys.AWAITING_HUMAN):
        return
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} `{WorkflowLabel.BLOCKED}` without "
        "recorded children; "
        "manual relabel suspected.",
        reason="blocked_no_children",
    )
    gh.write_pinned_state(issue, state)


def _unheld(gh: GitHubClient, issue: Issue) -> Issue | None:
    """The parent as GitHub answers for it now, where no `paused` or `backlog` stands on it; None otherwise.

    The dispatcher's hold check is taken ahead of the scan, which is a request
    per child. An issue nobody could fetch holds as well.
    """
    try:
        fetched = gh.get_issue(issue.number)
    except Exception:
        log.exception("issue=#%d could not be read for a hold ahead of going back to ready; holding it", issue.number)
        return None
    hold = hard_skip_control_label(fetched)
    if hold is None:
        return fetched
    log.info(
        "issue=#%d carries %r; its children are done, and it waits on blocked until that is lifted",
        issue.number, str(hold),
    )
    return None


def _complete_blocked_parent(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> None:
    """Say every child resolved and hand the parent back to `ready`, on the issue as it reads right then.

    A hold read behind the notice, or a parent that will not read there, stops it
    with neither label nor pinned state written.
    """
    _comments._post_issue_comment(
        gh, issue, state,
        ":white_check_mark: all children resolved; ready for implementation.",
    )
    current = _unheld(gh, issue)
    if current is None:
        return
    state.clear_park()
    gh.move_workflow_label(current, WorkflowLabel.READY)
    gh.write_pinned_state(issue, state)


def _retired_for_implementation(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
) -> bool:
    """Whether a settled parent may go back to its own work, its late cycle retired first.

    The ordinary split's attempt goes too: every child its receipts name has
    resolved, so there is nothing left for a recovery to adopt by it. It goes
    in the write that retires or ends the cycle where there is one, and in a write
    of its own where there is none -- either way while the label is still `blocked`,
    because the flip sets the label before it writes, and a pass that died
    between the two would leave the attempt standing on a `ready` parent. A
    parent recording neither costs no write here. What the retirement drops and
    keeps, and why, is in the `_handle_blocked` section the module links.

    A close latched ahead of the retirement, or observed during its write
    (`umbrella._reinstated`), ends the cycle instead and answers False.
    """
    attempt = state.get(_state._SPLIT_ATTEMPT)
    state.set(_state._SPLIT_ATTEMPT, None)
    if not _late_state.read_late_generation(state).is_present:
        if attempt is not None:
            gh.write_pinned_state(issue, state)
        return True
    if _late_close_observation._latched_close_ends(gh, spec, issue, state):
        return False
    live = _umbrella_terminal._retired_cycle(state)
    retiring = _retiring_cycles.retiring(spec.slug, issue.number, live.cycle_id, gh.repo_id)
    with retiring.held():
        gh.write_pinned_state(issue, state)
    return not _umbrella._reinstated(gh, issue, state, live, retiring)


def _handle_blocked(gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue) -> None:
    """Poll the children, and park, release, or complete by what their labels and states read."""
    state = _record_admission.admitted_state(gh, issue)
    children = state.get(_state._CHILDREN) or []

    if not children:
        _handle_empty_blocked_parent(gh, issue, state)
        return

    scan = _parents._usable_child_scan(gh, spec, issue, state, children)
    if scan is None:
        return
    if all(label == _state._DONE for label in scan.labels.values()):
        if _unheld(gh, issue) is None:
            return
        if _late_cleanup._settled_before_implementation(
            gh, spec, issue, state, scan,
        ) and _retired_for_implementation(gh, spec, issue, state):
            _complete_blocked_parent(gh, issue, state)
        return

    held = _activation._activate_ready_children(
        gh, spec, issue, state, scan,
    )
    _activation._log_held_children(
        issue, "blocked", children, scan.labels, held,
    )
