# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Keep an accepted plan handoff in step with its PR while the branch stands on the recorded baseline.

The re-anchor here moves the branch BEFORE it records where it put it. So the
move writes a marker first, and a tip past the baseline is read as a
developer's only with none standing.

When the branch is moved, what ends the watch, and what an unwatched amendment
costs are in `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import (
    creation as _worktree_creation,
    naming as _naming,
    recovery as _worktree_recovery,
)
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.stages.discussion.state import _PLAN_SHA
from orchestrator.workflow.stages.implementing import (
    plan_reading as _plan_reading,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")


def _reconcile_open_plan_handoff(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
) -> bool:
    """Catch an unspent handoff up to its plan PR, or hold the tick on it."""
    baseline = _accepted_handoff_baseline(state)
    if baseline is None:
        return False
    unspent = _handoff_unspent(spec, issue, state, baseline)
    if unspent is None:
        log.warning(
            "issue=#%s holding the accepted plan handoff: the branch tip "
            "could not be read, so nothing here can say whether a developer "
            "has committed on it", issue.number,
        )
        return True
    if unspent:
        return _readvance_plan_handoff(gh, spec, issue, state)
    return False


def _accepted_handoff_baseline(state: PinnedState) -> str | None:
    """The tip an accepted plan handoff recorded, while its records stand.

    None where the baseline, the plan commit, or the pull request number is missing.
    """
    baseline = str(state.get(_state._READ_ONLY_BASELINE_SHA) or "")
    if not baseline or not state.get(_PLAN_SHA):
        return None
    if state.get(_pinned_keys.PR_NUMBER) is None:
        return None
    return baseline


def _handoff_unspent(
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    baseline: str,
) -> bool | None:
    """Whether the handoff is treated as unspent, or None where the branch tip would not read.

    A move still marked in flight answers yes whatever the tip is: nothing is
    spawned between the marker's write and the one that retires it. Otherwise
    the tip is compared with the baseline, and who moved it is not asked.
    """
    if state.get(_state._HANDOFF_ANCHOR_SHA):
        return True
    tip = _worktree_recovery._branch_tip_sha(
        spec, _naming._resolve_branch_name(state, spec, issue.number),
    )
    if not tip:
        return None
    return tip == baseline


def _readvance_plan_handoff(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
) -> bool:
    """Move an unspent handoff onto whatever the plan PR carries now, or hold the tick (True).

    A PR that could not be read decides nothing. A head that could not be put on
    the branch leaves the marker standing, and the next tick reads the PR again.

    A MERGED plan is re-anchored even when its head has not moved. One not
    merged and still on the recorded head moves nothing.
    """
    reviewed = _plan_reading._read_plan_pr(gh, issue, state.get(_pinned_keys.PR_NUMBER))
    if reviewed is None:
        return True
    # A road past here can hand the branch and the tree standing at the
    # issue's path to a developer, so both are held to the issue's own first.
    _naming._resolve_branch_name(state, spec, issue.number)
    _worktree_creation._retained_checkout(spec, issue.number)
    recorded = str(state.get(_PLAN_SHA) or "")
    if reviewed.head == recorded and not reviewed.merged:
        return _spend_handoff_anchor(gh, issue, state)
    state.set(_state._HANDOFF_ANCHOR_SHA, reviewed.head)
    gh.write_pinned_state(issue, state)
    inherited = _plan_reading._inherited_tip(spec, issue, state, reviewed)
    if inherited.pending:
        return True
    state.set(_PLAN_SHA, reviewed.head)
    state.set(_state._READ_ONLY_BASELINE_SHA, inherited.sha)
    state.set(_state._HANDOFF_ANCHOR_SHA, None)
    gh.write_pinned_state(issue, state)
    return False


def _spend_handoff_anchor(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Retire a marker where the plan PR is back on the recorded head, and continue."""
    if state.get(_state._HANDOFF_ANCHOR_SHA):
        state.set(_state._HANDOFF_ANCHOR_SHA, None)
        gh.write_pinned_state(issue, state)
    return False
