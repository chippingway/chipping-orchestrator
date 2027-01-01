# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a decomposed parent reads off its children before it acts on them.

The scan is one fresh read of every recorded child's issue and workflow label,
and fresh is all it is: another poller on this host can move a child the moment
it returns, so a write to a child is decided on a reading taken again under that
child's writer claim, never on the scan alone.

What each child state earns the parent, and when an edited umbrella is re-decomposed
instead, is in `docs/state-machine.md#_handle_blocked-label-workflowblocked` and
`docs/state-machine.md#user-content-drift-detection`.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    drift as _drift,
    guards as _guards,
    terminals as _terminals,
)
from orchestrator.workflow.stages.decomposition import (
    child_claims as _child_claims,
    drift as _decomposition_drift,
    ready_notice as _ready_notice,
    state as _state,
)
from orchestrator.workflow.stages.decomposition.models import _ChildScan
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# The labels a closed child is not counted as closed by hand on: the two
# terminals, and `in_review`, whose closed issue the closed-issue sweep hands to
# that stage's own terminal, which ends it `done` or `rejected`.
_ENDED_LABELS = (_state._DONE, "rejected", "in_review")


def _route_parent_drift(
    gh: GitHubClient, issue: Issue, state: PinnedState
) -> bool:
    """Route an `umbrella` parent back to `decomposing` on a user-content edit.

    Returns True when drift was detected and the issue was re-routed
    (caller must return); False otherwise.
    """
    new_hash = _drift._detect_user_content_change(gh, issue, state)
    if new_hash is None:
        return False
    orphans = _decomposition_drift._account_discarded(gh, issue, state)
    _comments._post_issue_comment(gh, issue, state, _ready_notice.changed(orphans))
    state.set(_pinned_keys.USER_CONTENT_HASH, new_hash)
    _decomposition_drift._clear_decomposition_manifest(state)
    gh.set_workflow_label(issue, WorkflowLabel.DECOMPOSING)
    gh.write_pinned_state(issue, state)
    return True


def _read_child_labels(
    gh: GitHubClient, issue: Issue, children: list,
) -> _ChildScan | None:
    """Fetch each recorded child issue and its current workflow label.

    Returns a child scan with issues and labels keyed by child number, or
    None if any child read raised, rather than a partial picture.
    """
    child_labels: dict[int, str | None] = {}
    child_issues: dict[int, Issue] = {}
    for child_number in children:
        try:
            child_issue = gh.get_issue(int(child_number))
        except Exception:
            log.exception(
                "issue=#%s could not read child #%d", issue.number, child_number,
            )
            return None
        child_issues[int(child_number)] = child_issue
        child_labels[int(child_number)] = gh.workflow_label(child_issue)
    return _ChildScan(children, child_issues, child_labels)


def _park_rejected_children(
    gh: GitHubClient, issue: Issue, state: PinnedState, child_labels: dict,
) -> bool:
    """Park the parent when any child carries the `rejected` label.

    Returns True when one does (caller must return); False otherwise.
    Idempotent by `awaiting_human` so a rejected child does not re-park
    on every walk.
    """
    rejected = [
        child_number
        for child_number, child_label in child_labels.items()
        if child_label == "rejected"
    ]
    if not rejected:
        return False
    if state.get(_pinned_keys.AWAITING_HUMAN):
        return True
    rejected_refs = _state._issue_ref_list(rejected)
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} child issue(s) rejected: "
        f"{rejected_refs}; "
        "decide whether to re-decompose or close.",
        reason="child_rejected",
    )
    gh.write_pinned_state(issue, state)
    return True


def _closed_by_hand(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    owner: Issue,
    scan: _ChildScan,
    number: int,
) -> bool:
    """Whether a closed candidate is one no merge was found for, finalizing it where one was.

    Asked under the child's own writer claim, of the child and its pinned record
    read again behind it, since another poller may have finalized, relabelled, or
    reopened it since the scan. The scan takes that reading, and `done` where a
    merge finalized it. A child whose claim is refused, that will not read again,
    or that no longer reads as a candidate is neither finalized nor counted; nor is
    one whose record admission refuses, since a pull request a record nobody can
    read names is not one anything can say is unmerged. One whose recorded pull
    request could not be fetched is counted.
    """
    with _child_claims.held_child(gh, owner.number, number) as held:
        reread = held and scan.adopt(_read_child_labels(gh, owner, [number]))
        if not reread or not scan.closed_unended(number, _ENDED_LABELS):
            return False
        child_issue = scan.issues[number]
        try:
            reading = _child_claims.admitted_child(owner.number, child_issue, gh.read_pinned_state(child_issue))
        except _child_claims.ChildRefused:
            return False
        if _terminals._finalize_if_pr_merged(gh, spec, child_issue, reading):
            scan.labels[number] = _state._DONE
            return False
        return True


def _park_manually_closed_children(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
    scan: _ChildScan,
) -> bool:
    """Park the parent when `_closed_by_hand` counts a closed child.

    Returns True when it counts one (caller must return); False otherwise. It is
    asked of each child the scan read closed on a label outside `_ENDED_LABELS`.

    A closed child no later pass relabels keeps the label it was closed on, so
    without this park the parent would wait forever for a child that is gone.
    """
    candidates = [number for number in scan.issues if scan.closed_unended(number, _ENDED_LABELS)]
    manually_closed = [number for number in candidates if _closed_by_hand(gh, spec, issue, scan, number)]
    if not manually_closed:
        return False
    if state.get(_pinned_keys.AWAITING_HUMAN):
        return True
    closed_refs = _state._issue_ref_list(manually_closed)
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} child issue(s) closed without reaching "
        f"`done` or `rejected`: "
        f"{closed_refs}; "
        "decide whether to re-decompose or close.",
        reason="child_manually_closed",
    )
    gh.write_pinned_state(issue, state)
    return True


def _parked_on_children(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    scan: _ChildScan,
) -> bool:
    """Whether a rejected child, or one closed by hand, stops this parent for a human."""
    if _park_rejected_children(gh, issue, state, scan.labels):
        return True
    return _park_manually_closed_children(gh, spec, issue, state, scan)


def _usable_child_scan(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    children: list,
) -> _ChildScan | None:
    scan = _read_child_labels(gh, issue, children)
    if scan is None:
        return None
    if _parked_on_children(gh, spec, issue, state, scan):
        return None
    return scan
