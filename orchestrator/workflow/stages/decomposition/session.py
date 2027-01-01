# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The decomposer session an issue is locked to: taken, resumed, and retired.

A run here uses the command the issue has pinned, where it has one, whatever `DECOMPOSE_AGENT` says
now (`docs/workflow.md#in-flight-session-lock--pinned-full-spec-until-the-session-ends`). When a
tick spawns, resumes, or retires one is in
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing` ("`_handle_decomposing`").
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import decomposition as _worktree_decomposition
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    decomposition_prompts as _decomposition_prompts,
    locked_session as _locked_session,
    park_watermarks as _park_watermarks,
    prompt_context as _prompt_context,
    retry_budget as _retry_budget,
    run_charge_state as _run_charge_state,
    usage as _usage,
)
from orchestrator.workflow.stages.decomposition import replies as _replies, state as _state
from orchestrator.workflow.stages.decomposition.models import _DecomposerRunPlan

# What this stage's spawns are charged and attributed under. The budget is
# shared with implementing, so the name is what tells a park taken here from
# one taken there.
_DECOMPOSING_STAGE = "decomposing"


_DECOMPOSER_PINS = _locked_session.SessionPins(
    agent_key=_state._DECOMPOSER_AGENT,
    session_key=_state._DECOMPOSER_SESSION_ID,
)


def _read_decomposer_session(state: PinnedState) -> _locked_session.LockedSession:
    """Return the decomposer session an issue is locked to.

    An issue with no pinned command reads the current `DECOMPOSE_AGENT` one
    with no session id; beside a pinned one, any session id but None is kept.
    """
    return _locked_session.read_locked_session(
        state, _DECOMPOSER_PINS, _locked_session.configured_decomposer(),
    )


def _spawn_fresh_decomposer(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
    replies: _replies.DecomposerReplies | None = None,
) -> _DecomposerRunPlan:
    """Consume a retry slot and spawn a fresh decomposer session.

    A plan carrying no result where the shared gate refuses the spawn
    (`_charge_or_park`), whatever that left staged written here.

    The conversation it quotes is the live thread's, save where the tick froze
    one: then it is that read's (`DecomposerReplies.conversation`), and the
    plan carries it for the run to settle. A refusal over such a read parks
    bounded, below the replies it held, since no run read them.
    """
    with _park_watermarks.bounded_parks(replies is not None):
        charged = _retry_budget._charge_or_park(gh, issue, state, stage=_DECOMPOSING_STAGE)
    if not charged:
        gh.write_pinned_state(issue, state)
        return _DecomposerRunPlan(agent_result=None)
    wt = _worktree_decomposition._ensure_decompose_worktree(spec, issue.number)
    session = _read_decomposer_session(state)
    handed = None if replies is None else replies.conversation(issue, state)
    # Staged whatever the run hands back, so one that returns no session id still leaves the command
    # it ran under for its disposition's write to pin.
    state.set("decomposer_agent", session.spec)
    decomposer_result = _usage._run_agent_tracked(
        gh, _run_charge_state.AgentRunBudget(issue=issue, state=state),
        agent_role="decomposer",
        stage="decomposing",
        backend=session.backend,
        prompt=_decomposition_prompts._build_decompose_prompt(
            spec, issue,
            _prompt_context._recent_comments_text(issue) if handed is None else handed.delivery.rendered_text,
            config.default_repo_specs(),
        ),
        cwd=wt,
        agent_spec=session.spec,
        extra_args=session.extra_args,
        retry_count=state.get(_pinned_keys.RETRY_COUNT),
    )
    if decomposer_result.session_id:
        state.set("decomposer_session_id", decomposer_result.session_id)
    return _DecomposerRunPlan(agent_result=decomposer_result, replies=handed)


def _resume_decomposer_on_human_reply(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
    replies: _replies.DecomposerReplies,
) -> _DecomposerRunPlan:
    """Resume the decomposer's locked session with the replies one frozen read delivers.

    An issue that recorded no session id runs a new conversation on those replies alone.

    A plan carrying no result, its worktree kept, where that read holds no
    reply to deliver. Nothing about the thread is staged here: the reply
    boundary and the requirements baseline move only once the run is back
    (`DecomposerReplies.settle`).
    """
    followup = replies.followup
    if followup is None:
        return _DecomposerRunPlan(agent_result=None, keep_worktree=True)
    wt = _worktree_decomposition._decompose_worktree_path(spec, issue.number)
    if not wt.exists():
        wt = _worktree_decomposition._ensure_decompose_worktree(
            spec, issue.number,
        )
    session = _read_decomposer_session(state)
    decomposer_result = _usage._run_agent_tracked(
        gh, _run_charge_state.AgentRunBudget(issue=issue, state=state),
        agent_role="decomposer",
        stage="decomposing",
        backend=session.backend,
        prompt=followup,
        cwd=wt,
        agent_spec=session.spec,
        resume_session_id=session.session_id,
        extra_args=session.extra_args,
        retry_count=state.get(_pinned_keys.RETRY_COUNT),
    )
    state.set(_pinned_keys.AWAITING_HUMAN, False)
    return _DecomposerRunPlan(agent_result=decomposer_result, replies=replies)


def _retire_decomposer_session(state: PinnedState) -> None:
    """Drop the session id, so no later reply resumes that conversation; the locked spec stays.

    It is separate from the spawn behind it because a spawn records an id only
    when the backend hands one back: a timeout or a question that surfaced none
    would leave the retired id standing for the next resume to replay.
    """
    state.set("decomposer_session_id", None)
