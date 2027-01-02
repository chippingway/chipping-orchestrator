# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Handing a published implementation on: one write, then the label.

Reached only behind the last readings of `report_handoff`, and nothing here
parks. What is left is a record to spend and a claim to give up, in that order:
past the label the issue belongs to another stage, and a record of this one's
left standing is not that stage's to spend.

The road to it is in `docs/state-machine.md#_handle_implementing-label-workflowimplementing`.
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import state as _dev_state
from orchestrator.workflow.engine import (
    report_binding as _report_binding,
    report_delivery as _report_delivery,
    retry_values as _retry_values,
)
from orchestrator.workflow.stages.discussion.state import (
    _PLAN_SHA as _DISCUSSION_PLAN_SHA,
)
from orchestrator.workflow.stages.implementing import (
    checkout_guards as _checkout,
    late_approval_state as _late_approval_state,
    late_park_state as _late_park_state,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel

# The park reasons this write spends: what each was waiting for has happened.
_SPENT_PARK_REASONS = frozenset((
    _state._AGENT_TIMEOUT,
    _dev_state._AGENT_SILENT,
    _dev_state._PARK_EXECUTION_FAILED,
    _report_delivery.UNDELIVERABLE_REPORT,
))


def _advance_to_validating(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    reached: _report_binding.ReportPublication,
    spec: _config_models.RepoSpec,
) -> bool:
    """Record the published PR/branch, reset the per-PR budgets, and hand off
    to `validating`; whether the label moved.

    Between the write and the label the checkout is proven the issue's own
    again (`checkout_guards._still_its_own`). Refused, the label stays and this
    answers False.
    """
    state.set(_pinned_keys.PR_NUMBER, reached.pull_request.number)
    # Hygiene rather than the plan guard itself, which asks the PR's head.
    state.set(_DISCUSSION_PLAN_SHA, None)
    _spend_records_the_label_ends(state)
    # `_resolve_branch_name` refuses a record that names a pull request and no branch.
    state.set(_pinned_keys.BRANCH, reached.branch)
    _reset_implementing_counters(state)
    gh.write_pinned_state(issue, state)
    if not _checkout._still_its_own(spec, issue.number, _worktree_paths._worktree_path(spec, issue.number)):
        return False
    gh.set_workflow_label(issue, WorkflowLabel.VALIDATING)
    return True


def _spend_records_the_label_ends(state: _pinned_state.PinnedState) -> None:
    """Drop what the label ends: the relabel's records, and those of an authorization in flight.

    The certified baseline and the anchor beside it say the relabel INTO this
    stage was accepted and nothing has published since.

    The other two are what an authorization handoff carries while it is in
    FLIGHT (`late_rollback`). The reading that handoff staged beside them is
    SPENT rather than dropped, for the reason in `docs/state-machine.md#pinned-state`.
    """
    state.set(_state._READ_ONLY_BASELINE_SHA, None)
    state.set(_state._HANDOFF_ANCHOR_SHA, None)
    state.set(_state._HELD_PUBLICATION, None)
    state.set(_state._HELD_PARK, None)
    _late_park_state._spends_a_held_reading(state)


def _reset_implementing_counters(state: _pinned_state.PinnedState) -> None:
    # The handoff's write resets the review counter, so validation starts on a fresh budget.
    state.set(_pinned_keys.REVIEW_ROUND, 0)
    # A later bounce back into implementing starts with a fresh window.
    state.set(_pinned_keys.RETRY_COUNT, 0)
    state.set(_pinned_keys.RETRY_WINDOW_START, None)
    # Kept past the budget it was bought under, a grant would hold the issue to it.
    state.set(_retry_values.RETRY_CAP_CONTINUED, None)
    # Published work ends the silent-park streak. A conversation retired as
    # failed stays retired, a quota stop that committed first included: its
    # record (`session_retirement`) is none of these counters.
    state.set(_dev_state._SILENT_PARK_COUNT, 0)
    # Left standing, a spent reason or watermark would mis-fire the timeout
    # recovery or a failed run's commit attribution on a later implementing hop,
    # and an undeliverable report's would read as a report still owed.
    if state.get(_pinned_keys.PARK_REASON) in _SPENT_PARK_REASONS:
        state.set(_pinned_keys.PARK_REASON, None)
    state.set(_dev_state._PRE_IMPLEMENT_SHA, None)
    # Left standing, the lease would pin the next publication to a head this
    # push has moved, and the debt would freeze the branch out of the base refresh.
    _late_approval_state._forget_approval(state)
