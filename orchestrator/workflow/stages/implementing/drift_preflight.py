# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the state has to answer before an edited or awaiting-human tick runs an agent.

An edit the session resume does not take is refused, said once, over commits
counted past the base and otherwise left to the prompt behind it
(`docs/state-machine.md#user-content-drift-detection`). An unanswered
`agent_timeout` park that reaches `_prepare_awaiting_dev_run` is tried for a
quiet recovery and not resumed there. The recovery's gate, the resume's prompt,
its settlement, and the road it is frozen on all read the tick's one frozen batch.
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.git.worktrees import (
    creation as _worktree_creation,
    naming as _naming,
    paths as _worktree_paths,
)
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import (
    completion_roads as _completion_roads,
    resume as _resume,
    resume_batch as _resume_batch,
    worktree as _worktree,
)
from orchestrator.workflow.engine import (
    comments as _comments,
    guards as _guards,
)
from orchestrator.workflow.stages.implementing import disposition as _disposition, models as _models, state as _state


def _handle_pre_session_drift(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
) -> str:
    # Admitted as the spawn behind this would admit them, before the checkout
    # is read or the park is cleared and announced: a refusal posts nothing.
    _naming._resolve_branch_name(state, spec, issue.number)
    _worktree_creation._retained_checkout(spec, issue.number)
    worktree = _worktree_paths._worktree_path(spec, issue.number)
    if _worktree_creation._has_new_commits(spec, worktree):
        if state.get(_pinned_keys.PARK_REASON) == _state._STALE_RECOVERED_WORK:
            return _state._EDIT_OWED_BY_THE_SPAWN
        _guards._park_awaiting_human(
            gh, issue, state,
            f"{config.HITL_MENTIONS} issue body changed but the "
            "worktree carries unpushed commits from a previous tick "
            "and no dev session is recorded. Refusing to push commits "
            "that never saw the edited requirements; decide whether "
            "to discard the recovered work (reset the branch) and "
            "let a fresh agent run, or accept it as-is.",
            reason=_state._STALE_RECOVERED_WORK,
            keep_reason=True,
            bounded=True,
        )
        gh.write_pinned_state(issue, state)
        return _state._EDIT_OWNS_THE_TICK
    if state.get(_pinned_keys.AWAITING_HUMAN):
        _comments._post_issue_comment(
            gh, issue, state,
            ":pencil2: issue content changed; clearing the park and "
            "spawning a fresh dev run against the updated requirements.",
        )
        state.clear_park()
    return _state._EDIT_OWED_BY_THE_SPAWN


def _recover_quiet_implementer_timeout(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    batch: _resume_batch._ReplyBatch,
) -> bool:
    if state.get(_pinned_keys.PARK_REASON) != _state._AGENT_TIMEOUT:
        return False
    # The replies the resume behind this would deliver: a comment only this
    # gate counted would hand the tick to a resume with nothing to deliver.
    if batch.comments or batch.reserved:
        return False
    recovery = _disposition._try_recover_implementing_timeout_park(
        gh, spec, issue, state,
    )
    if recovery == "pushed":
        gh.write_pinned_state(issue, state)
    return True


def _prepare_awaiting_dev_run(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    batch: _resume_batch._ReplyBatch,
) -> _models._PreparedDevRun | None:
    if _recover_quiet_implementer_timeout(gh, spec, issue, state, batch):
        return None
    worktree = _worktree._ensure_resume_worktree(spec, issue, state)
    checkout = _completion_roads.RoadCheckout(
        worktree,
        _naming._resolve_branch_name(state, spec, issue.number),
        _verification_probes._head_sha(worktree),
    )
    resumed = _resume._resume_developer_on_human_reply(
        gh, spec, issue, batch, completion=_completion_roads.reply_road(batch, checkout),
    )
    if resumed is None:
        return None
    worktree, agent_result, paused = resumed
    return _models._PreparedDevRun(agent_result, checkout.before_sha, paused, worktree)
