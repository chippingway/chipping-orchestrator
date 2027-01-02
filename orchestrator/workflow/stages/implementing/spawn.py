# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Deciding what one implementing tick actually runs, if anything.

A parked tick runs an agent on the human's reply alone. Any other asks its
roads in this order: an approved commit still owed its publication, recovered
commits, a fresh spawn. What each one does is in
`docs/state-machine.md#_handle_implementing-label-workflowimplementing`.

`before_sha` is captured for recovered commits as for a run (`models`): their
disposition asks whether a report describes that very head. The branch is
staged on every prepared run: whatever the next tick resolves has to be the
branch this one worked on.

A spawn's prompt, the record of what it quoted, and the road it is launched on
come off ONE read of the thread, and only a run that was invoked records that
delivery: a launch nothing started was handed nothing.
"""
from __future__ import annotations

import logging
from pathlib import Path

from github.Issue import Issue

from orchestrator import config
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.git.worktrees import (
    creation as _worktree_creation,
    naming as _naming,
)
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import (
    completion_roads as _completion_roads,
    developer_run as _developer_run,
    resume_batch as _resume_batch,
    session as _session,
    session_read as _session_read,
    state as _dev_state,
)
from orchestrator.workflow.engine import (
    decomposition_prompts as _decomposition_prompts,
    prompt_context as _prompt_context,
    prompt_inputs as _prompt_inputs,
    prompts as _prompts,
    retry_budget as _retry_budget,
    retry_ledger as _retry_ledger,
    run_charge_state as _run_charge_state,
    thread_delivery as _thread_delivery,
)
from orchestrator.workflow.stages.implementing import (
    candidate_recovery as _candidate_recovery,
    drift_preflight as _drift_preflight,
    models as _models,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")


def _spawn_implementer(
    gh: _client.GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    checkout: _completion_roads.RoadCheckout,
) -> _models._SpawnedRun | None:
    if not _charge_fresh_spawn(gh, issue, state):
        gh.write_pinned_state(issue, state)
        return None
    session = _session_read._read_dev_session(state)
    _session._pin_dev_command(state, session.spec)
    delivered = _prompt_context._delivered_thread(gh, issue, state)
    agent_result, paused = _developer_run._coordinate_developer_run(gh, _developer_run._DevRunRequest(
        budget=_run_charge_state.AgentRunBudget(issue=issue, state=state),
        worktree=checkout.worktree,
        prompt=_prompt_inputs.DeveloperPrompt(_prompts._build_implement_prompt(
            spec,
            delivered.issue_text,
            delivered.rendered_text,
            config.default_repo_specs(),
            split_rationale=_decomposition_prompts._handed_split_rationale(state),
        ), delivered.requirements_revision),
        launch=_developer_run._DevLaunch.for_session(state, _dev_state._IMPLEMENTING_STAGE, session, None),
        extra_args=session.extra_args,
        completion=_completion_roads.implementation_road(state, delivered, checkout),
    ))
    _session._persist_dev_session_after_run(state, agent_result, fresh_spawn=True)
    if agent_result.invoked:
        _thread_delivery.records_delivery(state, delivered)
    return agent_result, paused, delivered


def _charge_fresh_spawn(
    gh: _client.GitHubClient, issue: Issue, state: _pinned_state.PinnedState,
) -> bool:
    """Gate one fresh spawn, and make it a fresh SESSION where a grant pays.

    The grant is read BEFORE the charge and the retirement taken after it,
    because the gate is what spends the grant: read the other way round there
    would be nothing left to recognize. A refused tick retires nothing, since
    nothing ran.
    """
    granted = _retry_ledger._grant_is_unspent(state)
    if not _retry_budget._charge_or_park(
        gh, issue, state, stage=_dev_state._IMPLEMENTING_STAGE,
    ):
        return False
    if granted:
        _session._drop_poisoned_dev_session(state)
    return True


def _recovered_work_present(
    spec: config.RepoSpec, state: _pinned_state.PinnedState, worktree: Path, before_sha: str,
) -> bool:
    """Whether this tick takes up the commits already on the branch in place of a run, whoever left them.

    "Ahead of base" is the whole test unless a read-only relabel certified a
    baseline, which stands, answering False, until a head that was READ has
    moved off it and spends it; `_head_sha` reports its own failure as ""
    (`docs/state-machine.md#pinned-state`, "Pinned state").
    """
    if not _worktree_creation._has_new_commits(spec, worktree):
        return False
    baseline = state.get(_state._READ_ONLY_BASELINE_SHA)
    if not baseline:
        return True
    if not before_sha or str(baseline) == before_sha:
        return False
    state.set(_state._READ_ONLY_BASELINE_SHA, None)
    return True


def _ensure_dev_worktree(
    spec: config.RepoSpec, issue: Issue, state: _pinned_state.PinnedState,
) -> Path:
    """Prepare the dev checkout, restoring a pruned one from the right ref.

    A fresh implementing run belongs at base, and `_ensure_worktree` puts a
    missing branch there. An issue that already has a PR does not: it reaches
    this stage carrying commits the PR is open against -- a discussion relabel
    is one way in -- so `pr_number` decides, and `_ensure_pr_worktree` rebuilds a
    branch the clone has lost at what `creation._pr_branch_start_point` answers.
    """
    branch = _naming._resolve_branch_name(state, spec, issue.number)
    if state.get(_pinned_keys.PR_NUMBER) is None:
        return _worktree_creation._ensure_worktree(
            spec, issue.number, branch=branch,
        )
    return _worktree_creation._ensure_pr_worktree(
        spec, issue.number, branch=branch,
    )


def _prepare_active_dev_run(
    gh: _client.GitHubClient, spec: config.RepoSpec, issue: Issue, state: _pinned_state.PinnedState,
) -> _models._PreparedDevRun | None:
    """Run or recover one unparked dev tick, once the checkout can be trusted.

    The size gate's own recovery comes first, and it is here rather than in
    the preflight because it is a question about the RESTORED checkout. An
    approval this issue has not published yet names a commit, and that commit
    is the whole of what the tick is about: it publishes from the checkout
    standing on it, and parks for the worktree where nothing here can show it.
    """
    worktree = _ensure_dev_worktree(spec, issue, state)
    if _candidate_recovery._holds_approved_commit(gh, spec, issue, state, worktree):
        gh.write_pinned_state(issue, state)
        return None
    before_sha = _verification_probes._head_sha(worktree)
    if _recovered_work_present(spec, state, worktree, before_sha):
        log.info(
            "issue=#%d skipping agent; worktree already has commits",
            issue.number,
        )
        return _models._PreparedDevRun(
            _session_read._recovered_dev_result(state), before_sha, False, worktree,
            recovered=True,
        )
    checkout = _completion_roads.RoadCheckout(
        worktree, _naming._resolve_branch_name(state, spec, issue.number), before_sha,
    )
    spawned = _spawn_implementer(gh, spec, issue, state, checkout)
    if spawned is None:
        return None
    return _models._PreparedDevRun.from_spawn(spawned, before_sha, worktree)


def _prepare_dev_run(
    gh: _client.GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    batch: _resume_batch._ReplyBatch | None = None,
) -> _models._PreparedDevRun | None:
    """Set up and run (or recover) the dev agent for one implementing tick.

    Returns a prepared run for the caller to dispose, or None
    when the tick is already complete and the caller must return:
      * awaiting-human with an `agent_timeout` park and no human reply -> a
        silent `_try_recover_implementing_timeout_park` attempt (state written
        here on "pushed", left parked on "stuck");
      * awaiting-human resume with no reply this road may take -> nothing to do;
      * an approved commit still owed its publication -> its recovery (state written);
      * a fresh spawn the retry budget refuses (parked, state written).

    `batch` is the tick's frozen reply batch, which an awaiting-human run is
    resumed on; a caller holding none has one frozen here.
    """
    if state.get(_pinned_keys.AWAITING_HUMAN):
        prepared = _drift_preflight._prepare_awaiting_dev_run(
            gh, spec, issue, state,
            batch or _resume_batch._freeze(gh, issue, state),
        )
    else:
        prepared = _prepare_active_dev_run(gh, spec, issue, state)
    if prepared is not None:
        state.set(
            _pinned_keys.BRANCH,
            _naming._resolve_branch_name(state, spec, issue.number),
        )
    return prepared
