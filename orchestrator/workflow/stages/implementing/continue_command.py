# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""`/orchestrator continue` on a parked issue, answered ahead of the drift check and the resume.

Which parks it answers, refuses, or leaves to the resume is
`docs/state-machine.md#_handle_implementing-label-workflowimplementing`.

What it classifies is the tick's one frozen batch (`_parked_batch`), the one a
passthrough is resumed on; why both are one reading is on `resume_batch`.
"""
from __future__ import annotations

from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.git.worktrees import naming as _naming
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import state as _base_sync_state
from orchestrator.workflow.dev_session import (
    completion_roads as _completion_roads,
    resume as _resume,
    resume_batch as _resume_batch,
    resume_request as _resume_request,
    worktree as _worktree,
)
from orchestrator.workflow.engine import (
    guards as _guards,
    messages as _messages,
    park_watermarks as _park_watermarks,
    prompt_notes as _prompt_notes,
    usage as _usage,
)
from orchestrator.workflow.stages.implementing import (
    disposition as _disposition,
    models as _models,
    retry_cap as _retry_cap,
)


def _retry_parked_dev_session(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    batch: _resume_batch._ReplyBatch,
) -> None:
    """Retry a session-failure park on the neutral prompt, and dispose the result as the reply resume's is.

    The command comment(s) are marked consumed up front so the retry does not
    re-fire next tick -- every fresh reply is a bare continue here (the
    classifier's retry precondition), so this drops no guidance. The mark is staged, so
    a live hold leaves it unwritten. It names the last of those commands rather than
    the thread tip, and a fresh spawn is handed the batch's own conversation less those
    commands, so what that prompt quotes and what the mark covers are one reading.
    `user_content_hash` is deliberately NOT refreshed: a bare continue never
    shifts it, and masking it here would swallow a real body edit that landed
    in the same window before the dev could see it.
    """
    wt = _worktree._ensure_resume_worktree(spec, issue, state)
    state.set(
        _pinned_keys.LAST_ACTION_COMMENT_ID,
        max(comment.id for comment in batch.comments),
    )
    checkout = _completion_roads.RoadCheckout(
        wt,
        _naming._resolve_branch_name(state, spec, issue.number),
        _verification_probes._head_sha(wt),
    )
    wt, agent_result, paused = _resume._resume_dev_with_text(_resume_request._DevResumeRequest(
        gh, spec, issue, state, _prompt_notes._DEVELOPER_CONTINUE_RETRY_PROMPT,
        regrounding=batch.retrying,
        completion=_completion_roads.retry_road(batch, checkout),
    ))
    state.set(_pinned_keys.LAST_AGENT_ACTION_AT, _usage._now_iso())
    state.set(_pinned_keys.BRANCH, checkout.branch)
    # A shutdown-killed or held resume writes nothing here: only what the
    # run's own owners landed on the way stands, and the command stays
    # unconsumed for a later tick.
    if _guards._ignore_if_interrupted(issue, agent_result):
        return
    if paused:
        return
    _disposition._dispose_agent_result(
        gh, spec, issue, state,
        _models._PreparedDevRun(agent_result, checkout.before_sha, False, wt),
    )


def _handle_parked_continue_command(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    batch: _resume_batch._ReplyBatch | None,
) -> bool:
    """Answer an operator's `/orchestrator continue` on a parked issue, ahead of the drift check and the resume.

    True where the caller must stop: a retry or a refusal took the tick, or a spent-budget park still stands.
    False falls through to the normal flow: the issue is not parked, the park belongs to the refresh-time rebase
    loop, there is no new comment, another road owns the batch, no continue command is present, the command arrived
    alongside genuine guidance (which the normal resume / drift path feeds to the dev), or one the spent-budget
    park read for itself, apart from `batch`, has just bought another attempt (`retry_cap`).
    """
    if _retry_cap._park_owns_the_tick(gh, issue, state):
        return True
    decision = _parked_continue_decision(state, batch)
    if decision is None:
        return False
    if decision.action == "refuse":
        _park_watermarks._refuse_parked_continue(
            gh, issue, state, decision.comments,
        )
        gh.write_pinned_state(issue, state)
    else:
        _retry_parked_dev_session(
            gh, spec, issue, state, decision.batch,
        )
    return True


def _parked_batch(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> _resume_batch._ReplyBatch | None:
    """The frozen batch the classifier, the drift check, and the resume share, or None on a tick not parked."""
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return None
    return _resume_batch._freeze(gh, issue, state)


@dataclass(frozen=True)
class _ParkedContinueDecision:
    """What the classifier answered, and the one frozen read it answered off."""

    action: str
    batch: _resume_batch._ReplyBatch

    @property
    def comments(self) -> list:
        """The replies classified, which are the replies an answer consumes."""
        return list(self.batch.comments)


def _parked_continue_decision(
    state: PinnedState, batch: _resume_batch._ReplyBatch | None,
) -> _ParkedContinueDecision | None:
    if batch is None or not state.get(_pinned_keys.AWAITING_HUMAN):
        return None
    park_reason = state.get(_pinned_keys.PARK_REASON)
    # Ahead of the classifier: these are the base refresh's (`docs/state-machine.md#base-refresh`).
    if park_reason in _base_sync_state._AUTO_REBASE_PARK_REASONS:
        return None
    # Nothing to decide, or a batch the freeze reserved for the measurement or the authorization park's own
    # road, which this classifier may not consume (`docs/state-machine.md#pinned-state`, "HITL park").
    if batch.reserved or not batch.comments:
        return None
    action = _messages._continue_command_action(list(batch.comments), park_reason)
    if action == "passthrough":
        return None
    return _ParkedContinueDecision(action, batch)
