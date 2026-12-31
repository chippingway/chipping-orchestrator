# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One resume, the single retry behind it, and what each attempt may persist.

A resume is not always one agent run: where `FreshRetry` allows it, a stale or
overflowed session is replaced by a fresh one in the same worktree. That retry
happens here rather than a tick later so a Claude session GC'd between polls
need not park the issue for two ticks before recovering.

What a retry drops before it reads anything is `FreshRetry.prepare`'s. What holds an attempt, and with it the
retry behind it, is `developer_run`'s; the session a resume opens on is in
`docs/workflow.md#roles-at-a-glance` ("Session lifecycles").
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from orchestrator.agents.models import AgentResult
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import run_charge_state as _run_charge_state
from orchestrator.workflow.stages.implementing import (
    developer_run as _developer_run,
    fresh_retry,
    models as _models,
    quota_retirement as _quota_retirement,
    session as _session,
    worktree as _worktree,
)
from orchestrator.workflow.stages.implementing.resume_request import _DevResumeRequest

log = logging.getLogger("orchestrator.workflow")


@dataclass(frozen=True)
class _DevResumeContext:
    request: _DevResumeRequest
    worktree: Path
    plan: _models._DevResumePlan
    stage: str
    split_rationale: str | None

    @classmethod
    def build(
        cls, request: _DevResumeRequest,
    ) -> _DevResumeContext:
        split_rationale = request.split_rationale
        worktree = _worktree._ensure_resume_worktree(request.spec, request.issue, request.state)
        _quota_retirement._reconcile(request.gh, request.issue, request.state)
        plan = _session._resolve_dev_session_for_resume(request.issue, request.state)
        return cls(
            request=request,
            worktree=worktree,
            plan=plan,
            stage=request.resolved_stage,
            split_rationale=split_rationale,
        )

    def execute(self) -> tuple[Path, AgentResult, bool]:
        # Ahead of any attempt: where no `dev_agent` was pinned
        # the plan read the configuration, and a fresh conversation pinned
        # under no command could not be resumed by the next reply.
        _session._pin_dev_command(self.request.state, self.plan.session.spec)
        retry = fresh_retry.FreshRetry(self.request)
        agent_result, paused = self._run_attempt(
            fresh=self.plan.fresh_spawn,
            session_id=self.plan.session.session_id,
            observe=retry.observe,
        )
        if paused:
            return self.worktree, agent_result, True
        fresh_spawn = self.plan.fresh_spawn
        if retry.needed(self.plan, agent_result):
            delivery = retry.prepare(self.plan.session.session_id)
            if delivery is None:
                return self.worktree, agent_result, True
            if retry.issue_closed():
                # Not held, so a caller that settles an observed close reaches it on this tick.
                return self.worktree, agent_result, False
            log.info(
                "issue=#%d cleared stale or overflowed dev session %r and prepared a fresh attempt",
                self.request.issue.number, self.plan.session.session_id,
            )
            fresh_spawn = True
            agent_result, paused = self._run_attempt(
                fresh=True, session_id=None, delivery=delivery,
            )
            if paused:
                return self.worktree, agent_result, True
        _session._persist_dev_session_after_run(
            self.request.state,
            agent_result,
            fresh_spawn=fresh_spawn,
            resume_count=self.plan.resume_count,
            resumed_session_id=self.plan.session.session_id,
        )
        # Where the resume answered a park, that park is over.
        self.request.state.set(_pinned_keys.AWAITING_HUMAN, False)
        return self.worktree, agent_result, False

    def _run_attempt(
        self, *, fresh: bool, session_id: str | None, delivery=None, observe=None,
    ) -> tuple[AgentResult, bool]:
        session = self.plan.session
        request = self.request
        return _developer_run._coordinate_developer_run(request.gh, _developer_run._DevRunRequest(
            budget=_run_charge_state.AgentRunBudget(
                issue=request.issue, state=request.state, owed=request.owed,
            ),
            worktree=self.worktree,
            prompt=_session._build_dev_spawn_prompt(request, self.split_rationale, fresh=fresh, delivery=delivery),
            launch=_developer_run._DevLaunch.for_session(request.state, self.stage, session, session_id),
            extra_args=session.extra_args,
            observe_issue=observe,
            completion=request.completion,
        ))
