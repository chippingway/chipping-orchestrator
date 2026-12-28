# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One resume, the single retry behind it, and what each attempt may persist.

A resume is not one agent run: a session whose transcript was garbage-collected
or outgrew the context window fails deterministically, and the only recovery is
to drop the pinned id and spawn fresh in the same worktree. That retry happens
here rather than a tick later so a Claude session GC'd between polls does not
park the issue for two ticks before recovering.

Each attempt is one coordinated developer run (`developer_run`), built here
with the launch the plan names for it -- the pinned conversation, or none for
the fresh retry -- so the launch holds, the charge, the reply framing, quota
retirement, the live-pause reading, and the capture each attempt goes through
are that owner's.

The order the attempts and the writes are in is the contract. The command the
plan locked is pinned before the first attempt, as the first spawn pins its
own, so no conversation a resume opens is pinned under no command. The pause
check runs after BOTH runs, because each opens its own live-pause window -- the
first before the retry spawns a second agent, the second before the replacement
session is pinned or the park is cleared. Between attempts, `FreshRetry`
checkpoints the failed session's removal before reading replacement requirements.
If that read fails, the next tick can open a fresh conversation on the pending input.
Each attempt's usage is accounted as it returns, at the tracked boundary
(`usage._run_agent_tracked`), so a poisoned session's exit is counted though
only its retry is handed back, and an attempt whose accounting stayed
unresolved answers paused, so no retry is spawned behind it. A quota
retirement an earlier tick could not land is asked for before the resume plan
is built (`quota_retirement._reconcile`), so a retirement landed then is one
the plan reads, and one that will not land or will not read there keeps that
tick from launching at all. The stage
the run is attributed to is resolved once,
at build time, and an explicit `stage` wins over the label read off the issue:
a caller that just relabeled (validating -> fixing) names the stage it moved to
-- as does the recovery of a launch a handed request owes, on an issue already
on `fixing` -- so the attribution does not rest on the `Issue` it hands down:
one a relabel did not go through would charge the developer's run to the
reviewer's stage.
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
    # The split rationale a FRESH spawn is re-grounded with, read once off the
    # issue's own record as the run is built (`resume_request`). None is a
    # record holding none.
    split_rationale: str | None

    @classmethod
    def build(
        cls, request: _DevResumeRequest,
    ) -> _DevResumeContext:
        split_rationale = request.split_rationale
        worktree = _worktree._ensure_resume_worktree(request.spec, request.issue, request.state)
        # A quota retirement an earlier tick could not land is landed ahead of
        # the plan, so the plan reads it. One that still will not land, or will
        # not read, withholds the state, and the coordinator refuses the launch
        # on it -- whatever a second attempt there answers, or an operator
        # does to the record meanwhile -- so this tick, which can no longer
        # record what the launch leads to, makes none.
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
        # The command the plan locked is pinned before any attempt, as the
        # first spawn pins its own (`spawn`). Where no `dev_agent` was pinned
        # the plan read the configuration, and a fresh conversation pinned
        # under no command would be resumed by the next reply under whatever
        # the configuration says by then -- if at all, since the session read
        # resolves no conversation without one. A pinned command is rewritten
        # as it reads; a conversation pinned under none, which this plan
        # does not resume, is dropped first.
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
                # The late revision's caller settles the observed close on this tick.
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
        # A resume answers a fresh human signal, so the park it was waiting
        # on is over once the run is back.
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
            pause_guard=request.pause_guard,
            observe_issue=observe,
            completion=request.completion,
        ))
