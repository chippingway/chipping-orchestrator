# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""When the locked dev session is resumed or retired, and what a fresh one's prompt carries instead.

One session is pinned per issue and a resume asks the backend to continue its
whole transcript, so the interesting decisions are all about when to stop asking.
Retirement drops the id BEFORE the spawn so a spawn that returns no id of its
own cannot leave the next tick resuming the session this one just retired. How
stages share it, and when one is retired for good (`session_retirement`), is in
`docs/workflow.md#roles-at-a-glance` ("Session lifecycles").
"""
from __future__ import annotations

import logging
from dataclasses import replace

from github.Issue import Issue

from orchestrator import config
from orchestrator.agents.models import AgentResult
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    locked_session as _locked_session,
    prompt_context as _prompt_context,
    prompts as _prompts,
)
from orchestrator.workflow.engine.delivery_records import IssuePromptDelivery
from orchestrator.workflow.engine.prompt_inputs import DeveloperPrompt
from orchestrator.workflow.stages.implementing import (
    models as _models,
    resume_request as _resume_request,
    session_read as _session_read,
    session_retirement as _session_retirement,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")


def _is_poisoned_session_failure(
    backend: str, agent_result: AgentResult,
) -> bool:
    """Whether the run is recognized as a stale session or a context overflow, claude's alone (`session_read`).

    A fresh spawn is the only recovery from either.
    """
    return (
        _session_read._is_stale_session_failure(backend, agent_result)
        or _session_read._is_context_overflow_failure(backend, agent_result)
    )


def _drop_poisoned_dev_session(state: PinnedState) -> None:
    """Clear the pinned dev session id and both per-session counters, keeping the pinned `dev_agent` command.

    Which dropped pin is recorded is `session_retirement._clear_dev_session_pins`'s
    to say.
    """
    _session_retirement._clear_dev_session_pins(state)


def _pin_dev_command(state: PinnedState, spec: str) -> None:
    """Pin `spec` as the developer command, first dropping a conversation pinned under none.

    The run about to start does not resume such a conversation
    (`session_read._read_dev_session`), and no later one may under this command.
    """
    if not state.get(_state._DEV_AGENT) and _session_read._pinned_session_id(state) is not None:
        _drop_poisoned_dev_session(state)
    state.set(_state._DEV_AGENT, spec)


def _resolve_dev_session_for_resume(
    issue: Issue, state: PinnedState
) -> _models._DevResumePlan:
    """Plan a resume over the locked dev session, staging its retirement where `_planned_dev_session` decides one.

    A plan with no session id -- retired here, or none read on entry -- is a
    fresh spawn under the command the plan names.
    """
    resume_count = int(state.get(_state._DEV_RESUME_COUNT) or 0)
    session, retirement_reason = _planned_dev_session(state)
    if retirement_reason is not None:
        log.info(
            "issue=#%d retiring dev session %r (%s); starting fresh",
            issue.number, session.session_id, retirement_reason,
        )
        _drop_poisoned_dev_session(state)
        session = replace(session, session_id=None)
    return _models._DevResumePlan(
        session=session,
        fresh_spawn=session.session_id is None,
        resume_count=resume_count,
    )


def _planned_dev_session(state: PinnedState) -> tuple[_locked_session.LockedSession, str | None]:
    """The locked dev session a resume over `state` opens with, and why it retires first, if it does.

    Read only: `_resolve_dev_session_for_resume` stages the retirement.

    The retirement record is asked before either counter
    (`session_retirement`). Neither counter retires a session with no
    conversation pinned, since there is nothing to rotate.
    """
    session = _session_read._read_dev_session(state)
    recorded = _session_retirement._retired_session_reason(state, session.session_id)
    if recorded is not None or session.session_id is None:
        return session, recorded
    resume_count = int(state.get(_state._DEV_RESUME_COUNT) or 0)
    max_resumes = config.DEV_SESSION_MAX_RESUMES
    if max_resumes > 0 and resume_count >= max_resumes:
        return session, f"resume budget reached: {resume_count} >= {max_resumes}"
    silent_count = int(state.get(_state._SILENT_PARK_COUNT) or 0)
    if silent_count >= _state._SILENT_PARKS_BEFORE_FRESH_SESSION:
        return session, f"{silent_count} consecutive silent parks"
    return session, None


def _build_dev_spawn_prompt(
    request: _resume_request._DevResumeRequest,
    split_rationale: str | None,
    *,
    fresh: bool,
    delivery: IssuePromptDelivery | None = None,
) -> DeveloperPrompt:
    """Prompt text for a dev resume/spawn.

    An existing session gets the followup and any current issue requirements
    the caller supplies to update its transcript. A fresh spawn has no
    transcript, so it is re-grounded with `_build_fresh_respawn_preamble`
    (issue body + recent comments) pointed at the committed branch where the
    retired session's work survives.

    The conversation is the caller's frozen one wherever it holds one (`prompt_context._delivered_thread`). An
    EMPTY frozen conversation is still the caller's answer -- a retry on a thread carrying nothing but the
    commands it consumes freezes one -- so only a caller with no frozen conversation at all gets the read taken
    here. `delivery` is what a replacement after a failed resume prepared (`FreshRetry.prepare`). A resume is
    handed no split rationale: the transcript it would continue already holds it.
    """
    if not fresh:
        text = "\n\n".join(filter(None, (request.resume_context, request.followup_text)))
        return DeveloperPrompt(text, request.resumed_requirements, request.findings)
    preamble_specs = (
        [] if request.followup_has_tracked_repos else config.default_repo_specs()
    )
    delivery = delivery or request.fresh_delivery
    if delivery is None:
        delivery = _prompt_context.IssueRequirements.read(request.issue, request.state).conversation()
    preamble = _prompts._build_fresh_respawn_preamble(
        request.spec, delivery.issue_text, delivery.rendered_text, preamble_specs, split_rationale,
    )
    prompt = DeveloperPrompt(f"{preamble}\n\n{request.followup_text}", delivery.requirements_revision)
    return replace(prompt, findings=request.findings)


def _persist_dev_session_after_run(
    state: PinnedState,
    agent_result: AgentResult,
    *,
    fresh_spawn: bool,
    resume_count: int = 0,
    resumed_session_id: str | None = None,
) -> None:
    """Record the session id / resume budget after a dev run.

    A fresh spawn's id is pinned, or refused, by
    `session_retirement._pin_dev_session`, with its own resume budget from
    zero. A resumed session -- `resumed_session_id`, the conversation the plan
    resumed -- is charged one against the budget, only while that is still the
    conversation pinned and the record does not forbid resuming it.
    """
    if fresh_spawn:
        _session_retirement._pin_dev_session(state, agent_result.session_id)
        return
    pinned = _session_read._read_dev_session(state).session_id
    if pinned is None or pinned != resumed_session_id:
        return
    if _session_retirement._retired_session_reason(state, pinned) is None:
        state.set(_state._DEV_RESUME_COUNT, resume_count + 1)
