# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The two roads a question tick can take, the spawn they share, and the park an outcome earns.

The order each road keeps is in
`docs/state-machine.md#_handle_question-label-question` ("`_handle_question`").
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from orchestrator.agents.models import AgentResult
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    guards as _guards,
    locked_session as _locked_session,
    run_charge_state as _run_charge_state,
    usage as _usage,
)
from orchestrator.workflow.stages.question import models as _models, session as _session, state as _state


def _execute_question_prompt(
    run: _models._QuestionRun,
    session: _locked_session.LockedSession,
    prompt: str,
    worktree: Path,
    resume_session_id: str | None = None,
) -> AgentResult:
    """Run one question prompt and stage any session id it returns, whatever else came of the run:
    the park over a CLI that failed after handing one back still names the conversation to resume.
    """
    question_result = _usage._run_agent_tracked(
        run.gh,
        _run_charge_state.AgentRunBudget(issue=run.issue, state=run.state),
        agent_role=_state._QUESTION_STAGE,
        stage=_state._QUESTION_STAGE,
        backend=session.backend,
        prompt=prompt,
        cwd=worktree,
        agent_spec=session.spec,
        resume_session_id=resume_session_id,
        extra_args=session.extra_args,
    )
    if question_result.session_id:
        run.state.set(_state._QUESTION_SESSION_KEY, question_result.session_id)
    return question_result


def _resume_question_on_human_reply(
    run: _models._QuestionRun,
) -> AgentResult | None:
    """Answer new issue-thread comments, on the question session where one is recorded.

    Returns the AgentResult, or None if no reply is waiting above the watermark.
    A branch or checkout refused raises `naming.BranchRefused`, which leaves
    every reply unread.
    """
    branch = _naming._resolve_branch_name(run.state, run.spec, run.issue.number)
    new_comments = _session._consume_new_human_replies(
        run.gh, run.issue, run.state,
    )
    if new_comments is None:
        return None
    worktree = _worktree_creation._retained_checkout(
        run.spec, run.issue.number,
    ) or _worktree_creation._ensure_worktree(run.spec, run.issue.number, branch=branch)
    session = _session._read_question_session(run.state)
    question_result = _execute_question_prompt(
        run,
        session,
        _session._build_question_resume_prompt(
            run, new_comments, session.session_id,
        ),
        worktree,
        session.session_id,
    )
    # The reply answered that park; whether another stands is the outcome's to say.
    run.state.set(_pinned_keys.AWAITING_HUMAN, False)
    return question_result


def _spawn_fresh_question(run: _models._QuestionRun) -> AgentResult:
    """Open a new session on the full prompt in the issue's worktree, new unless one is reused."""
    worktree = _worktree_creation._ensure_worktree(
        run.spec,
        run.issue.number,
        branch=_naming._resolve_branch_name(
            run.state, run.spec, run.issue.number,
        ),
    )
    session = _session._read_question_session(run.state)
    # Stage the full spec before the spawn so a run that returns no session
    # id still locks future replies to the backend and args that actually ran.
    run.state.set(_state._QUESTION_AGENT_KEY, session.spec)
    prompt = _session._build_first_round_question_prompt(run)
    return _execute_question_prompt(run, session, prompt, worktree)


def _select_question_run(
    run: _models._QuestionRun,
) -> AgentResult | None:
    """Resume a parked conversation or open a new session, by the road the record opened on.

    None is a resume with no new reply to answer.
    """
    if run.route == _state._ROUTE_QUESTION_RESUME:
        return _resume_question_on_human_reply(run)
    return _spawn_fresh_question(run)


def _park_question(
    run: _models._QuestionRun,
    message: str,
    *,
    reason: str,
) -> None:
    """Park the issue awaiting human with the question-stage reason tag, kept as
    the durable `park_reason`, and ask for the pinned write.
    """
    _guards._park_awaiting_human(
        run.gh, run.issue, run.state, message,
        reason=reason,
        keep_reason=True,
        **_question_correlation(run),
    )
    run.gh.write_pinned_state(run.issue, run.state)


def _question_correlation(run: _models._QuestionRun) -> dict[str, Any]:
    """The bounded identifiers a question park reports beside its reason, None for one not held."""
    return _guards._screened_correlation({
        "route": run.route,
        "agent_role": _state._QUESTION_STAGE,
        "session_id": run.state.get(_state._QUESTION_SESSION_KEY) or None,
        "pr_number": _guards._safe_int(run.state.get(_pinned_keys.PR_NUMBER)),
    })
