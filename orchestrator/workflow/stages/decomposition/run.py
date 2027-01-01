# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One `decomposing` tick: what runs before the agent, and what the agent earns.

The order the steps below run in is the contract, set out in
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing` ("`_handle_decomposing`").

The worktree is torn down by an `ExitStack` callback rather than at each exit,
because `keep_worktree` is decided in the middle of that sequence and every
path after it -- including one that raises -- has to honor the decision.
"""
from __future__ import annotations

import logging
from contextlib import ExitStack

from github.Issue import Issue

from orchestrator import config
from orchestrator.git.verification import status as _worktree_status
from orchestrator.git.worktrees import creation as _worktree_creation, decomposition as _worktree_decomposition
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.workflow.engine import (
    guards as _guards,
    park_watermarks as _park_watermarks,
    record_admission as _record_admission,
)
from orchestrator.workflow.stages.decomposition import (
    correction_reconcile as _correction_reconcile,
    drift as _drift,
    handoff as _handoff,
    late_coordinator as _late_coordinator,
    outcomes as _outcomes,
    recovery as _recovery,
    replies as _replies,
    retry_cap as _retry_cap,
)
from orchestrator.workflow.stages.decomposition.late_result_models import _LateDisposition
from orchestrator.workflow.stages.decomposition.models import _DecomposerCleanup, _DecomposerRunPlan

log = logging.getLogger("orchestrator.workflow")


def _prepare_decomposer_run(
    gh: _client.GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
) -> _DecomposerRunPlan:
    # A reroute `ready` landed is answered by this label, so its marker goes
    # before anything below can run a decomposer or hand the issue back there.
    if not _drift._retires_ready_reroute(gh, issue, state):
        return _DecomposerRunPlan(agent_result=None)

    current = _correction_reconcile.recovers_park(gh, issue, state)
    if current is None:
        return _DecomposerRunPlan(agent_result=None, keep_worktree=True)

    # A thread nobody could read holds the tick with the park, and any worktree it is keeping for
    # inspection, as they stand.
    frozen = _replies.reads_the_thread(current, state)
    replies = _replies.freeze(gh, current, state) if frozen else None
    if frozen and replies is None:
        return _DecomposerRunPlan(agent_result=None, keep_worktree=True)
    return _run_on_the_reading(gh, spec, current, state, replies)


def _run_on_the_reading(
    gh: _client.GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    replies: _replies.DecomposerReplies | None,
) -> _DecomposerRunPlan:
    """The run this tick earns, decided on the one reading the tick froze (None for one that froze none)."""
    # User-content drift FIRST, so it runs BEFORE the half-finished recovery:
    # otherwise recovery could finalize against a stale manifest when the issue
    # was edited during a crash window.
    _drift._reset_decomposing_on_drift(gh, issue, state, replies)
    if replies is not None and replies.followup is not None and _replies.parked(state):
        _recovery._release_an_empty_split(gh, issue, state)

    if (
        _recovery._recover_stale_manifest(gh, spec, issue, state)
        or _handoff._route_disabled_to_implementing(gh, spec, issue, state)
    ):
        return _DecomposerRunPlan(agent_result=None)

    return _correction_reconcile.run_for_the_tick(gh, spec, issue, state, replies)


def _process_decomposer_run(
    gh: _client.GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    run_plan: _DecomposerRunPlan,
) -> None:
    """Dispose of a finished decomposer run, its parks bounded where the plan is `bounded`."""
    if run_plan.agent_result is None:
        return
    with _park_watermarks.bounded_parks(run_plan.bounded):
        _dispose_decomposer_run(gh, spec, issue, state, run_plan)


def _dispose_decomposer_run(
    gh: _client.GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    run_plan: _DecomposerRunPlan,
) -> None:
    """Settle one finished run, then hold it, park it, or dispatch its manifest."""
    decomposer_result = run_plan.agent_result
    if _guards._ignore_if_never_invoked(issue, decomposer_result):
        return

    if _outcomes._settle_decomposer_run(gh, issue, state, run_plan):
        return

    # The decomposer is read-only. Preserve a changed worktree for operator
    # inspection, setting the cleanup policy before parking or persistence can
    # raise and unwind the handler's exit stack.
    wt = _worktree_decomposition._decompose_worktree_path(spec, issue.number)
    if (
        _worktree_creation._has_new_commits(spec, wt)
        or _worktree_status._worktree_dirty_files(wt)
    ):
        run_plan.keep_worktree = True
        _outcomes._park_dirty_worktree(gh, issue, state, run_plan)
        return

    # An interrupted run has no trustworthy manifest. The read-only check
    # stays first so changes left by a killed run remain available to inspect.
    if _guards._ignore_if_interrupted(issue, decomposer_result):
        return

    # A rejected manifest's one correction, launched in its place, is disposed
    # of exactly as this run was, on the same plan; it earns none of its own.
    if _outcomes._dispatch_decomposer_manifest(gh, spec, issue, state, run_plan):
        with _park_watermarks.bounded_parks(run_plan.bounded):
            _dispose_decomposer_run(gh, spec, issue, state, run_plan)


def _late_adjudication_owns_the_tick(
    gh: _client.GitHubClient, spec: config.RepoSpec, issue: Issue, state: _pinned_state.PinnedState,
) -> bool:
    """Whether this `decomposing` tick belongs to the late size gate.

    A candidate the gate settled under the ceiling is handed back to
    publication here, which takes the tick too.
    """
    adjudicated = _late_coordinator._adjudicate_late_generation(
        gh, spec, issue, state,
    )
    if adjudicated.disposition != _LateDisposition.NOT_LATE:
        return True
    return _handoff._settled_candidate_owns_the_tick(gh, spec, issue, state)


def _handle_decomposing(gh: _client.GitHubClient, spec: config.RepoSpec, issue: Issue) -> None:
    state = _record_admission.admitted_state(gh, issue)
    # Ahead of the late route as well as the gates below it: a retry-cap park
    # is this budget's, not the size gate's, and the sentence it owes is owed
    # whichever of the two questions wearing this label the tick is about.
    _retry_cap._replay_owed_notice(gh, issue, state)
    if _late_adjudication_owns_the_tick(gh, spec, issue, state):
        return
    if _retry_cap._park_owns_the_tick(gh, issue, state):
        return
    cleanup = _DecomposerCleanup(
        gh=gh,
        spec=spec,
        issue=issue,
        run_plan=_DecomposerRunPlan(agent_result=None),
    )
    with ExitStack() as cleanup_stack:
        cleanup_stack.callback(cleanup.close)
        cleanup_stack.push(cleanup.keeps_on_refusal)
        cleanup.run_plan = _prepare_decomposer_run(
            gh,
            spec,
            issue,
            state,
        )
        _process_decomposer_run(
            gh,
            spec,
            issue,
            state,
            cleanup.run_plan,
        )
