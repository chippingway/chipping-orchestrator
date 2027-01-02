# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether the refresh may touch a discovered worktree at all, asked in order.

These answers live together because they are one kind
of answer -- a refusal that ends the sync before any rewrite is attempted --
and because the order they are asked in is a property of its own: an
operator's hard-skip comes first, then every record that costs no read of the
checkout, then the read-only conversation stages and the parks they leave
behind, and last the one gate that does pay for a read, so an issue some
cheaper answer already froze never pays for it.

Which records freeze a branch is `frozen`'s to say. Why each does, under which
labels, and why an auto-rebase anchor sets most of them aside are in
`docs/state-machine.md#base-refresh` ("Base refresh").
"""
from __future__ import annotations

import logging
from pathlib import Path

from github.Issue import Issue

from orchestrator.github import (
    client as _client,
    labels as _labels,
    pinned_state as _pinned_state,
)
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import frozen as _frozen
from orchestrator.workflow.auto_rebase.state import _PENDING_PUSH_SHA
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.base_sync")

_READ_ONLY_STAGE_LABELS: tuple[str, ...] = (
    str(WorkflowLabel.QUESTION), str(WorkflowLabel.DISCUSSION),
)

_DECIDED_STAGE_LABELS: tuple[str, ...] = (
    str(WorkflowLabel.IMPLEMENTING), str(WorkflowLabel.DECOMPOSING),
)


def _issue_worktree_number(worktree: Path) -> int | None:
    """The number in the name of an `issue-<n>` directory, or None where there is none to read."""
    if not worktree.is_dir() or not worktree.name.startswith("issue-"):
        return None
    try:
        return int(worktree.name[len("issue-"):])
    except ValueError:
        return None


def _base_sync_issue(
    gh: _client.GitHubClient, issue_number: int,
) -> Issue | None:
    """Return the issue for a worktree, or None when it is not retrievable."""
    try:
        return gh.get_issue(issue_number)
    except Exception:  # noqa: BLE001 - an unretrievable issue is skipped, not raised through
        log.debug(
            "issue=#%d not retrievable; skipping base sync", issue_number,
        )
        return None


def _issue_skips_base_sync(
    issue: Issue,
    issue_number: int,
    state: _pinned_state.PinnedState,
    worktree: Path,
) -> bool:
    """Whether a label, a pinned record, or the commit its checkout stands on keeps the refresh off this issue."""
    if _hard_skipped(issue, issue_number) or _state_holds_the_branch(
        issue_number, state,
    ):
        return True
    if _in_a_read_only_stage(issue, issue_number, state):
        return True
    return _stands_on_an_unhanded_commit(
        issue, worktree, issue_number, state,
    )


def _hard_skipped(issue: Issue, issue_number: int) -> bool:
    """Whether an operator's control label keeps the refresh off this issue."""
    skip_label = _labels.hard_skip_control_label(issue)
    if skip_label is None:
        return False
    log.debug(
        "issue=#%d has %r; skipping base sync", issue_number, skip_label,
    )
    return True


def _in_a_read_only_stage(
    issue: Issue, issue_number: int, state: _pinned_state.PinnedState,
) -> bool:
    """Whether a conversation stage, or a park one left, holds the tree.

    The park outlasts the label: rebased in the tick an operator's relabel opens,
    the branch is refused by the read-only guard, and the reset to the round's tip
    that refusal asks for only hands the next tick the same rebase to redo. Beside
    an auto-rebase anchor only the label holds it.
    """
    parked = state.get(_pinned_keys.AWAITING_HUMAN) and not state.get(_PENDING_PUSH_SHA)
    park_reason = state.get(_pinned_keys.PARK_REASON) if parked else None
    for stage_label in _READ_ONLY_STAGE_LABELS:
        if _labels.issue_has_workflow_label(issue, stage_label):
            log.debug(
                "issue=#%d has %r label; skipping base sync (read-only stage)",
                issue_number,
                stage_label,
            )
            return True
        if isinstance(park_reason, str) and park_reason.startswith(f"{stage_label}_"):
            log.debug(
                "issue=#%d carries an unconsumed %r park; skipping base sync",
                issue_number,
                park_reason,
            )
            return True
    return False


def _stands_on_an_unhanded_commit(
    issue: Issue,
    worktree: Path,
    issue_number: int,
    state: _pinned_state.PinnedState,
) -> bool:
    """Whether a commit this issue still owes a step holds its branch still.

    Only under a label in `_DECIDED_STAGE_LABELS`, either one for either record
    (`_frozen._HEAD_HELD_KEYS`).
    """
    if not any(
        _labels.issue_has_workflow_label(issue, stage_label)
        for stage_label in _DECIDED_STAGE_LABELS
    ):
        return False
    return _frozen._stands_on_a_decided_commit(worktree, issue_number, state)


def _state_holds_the_branch(
    issue_number: int, state: _pinned_state.PinnedState,
) -> bool:
    """Whether the pinned comment alone holds this branch still.

    Beside an auto-rebase anchor only the late claims and a captured completion nothing has
    resolved hold it.
    """
    anchored = bool(state.get(_PENDING_PUSH_SHA))
    held = (
        _frozen._late_claims(state) + _frozen._completion_unresolved(state) if anchored
        else _frozen._held_records(state)
    )
    if held:
        log.debug(
            "issue=#%d holds unspent read-only state (%s); skipping base sync",
            issue_number, ", ".join(held),
        )
        return True
    if not anchored and _frozen._awaits_a_commit_of_its_own(state):
        log.debug(
            "issue=#%d is parked on %r, which is waiting on a commit of this "
            "branch's own; skipping base sync until it is answered",
            issue_number, state.get(_pinned_keys.PARK_REASON),
        )
        return True
    return False
