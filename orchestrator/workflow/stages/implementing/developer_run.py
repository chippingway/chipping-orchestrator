# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One coordinated developer run, and the identity each of its attempts is charged under.

The order of effects around each attempt is the contract. The completion capture, where the caller froze a road
for one, is asked last, even where the return already holds the tick (`_DevRunCoordinator._paused`). What refuses
a launch, holds a return, or is captured is in `docs/state-machine.md#_handle_implementing-label-workflowimplementing`.
"""
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from github.Issue import Issue

from orchestrator.agents.models import AgentResult, is_shutdown_sweep_interrupted
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.settings import agent_backends as _agent_backends
from orchestrator.workflow.engine import (
    completion_state as _completion_state,
    guards as _guards,
    prompt_notes as _prompt_notes,
    run_charge_state as _run_charge_state,
    run_circuit as _run_circuit,
    run_requests as _run_requests,
    task_snapshots as _task_snapshots,
    usage as _usage,
)
from orchestrator.workflow.engine.locked_session import LockedSession
from orchestrator.workflow.engine.prompt_inputs import DeveloperPrompt
from orchestrator.workflow.stages.implementing import (
    completion_roads as _roads,
    quota_retirement as _quota_retirement,
    session as _session,
    session_retirement as _session_retirement,
)

log = logging.getLogger("orchestrator.workflow")

_DEVELOPER = "developer"


@dataclass(frozen=True)
class _DevLaunch:
    """Every field one developer attempt is fingerprinted by, beside its role.

    `resume_session_id` is the conversation the attempt resumes, None for a
    fresh one; an Antigravity continuation is charged as a resume of the
    conversation the attempt before it returned.
    """

    stage: str
    backend: str
    agent_spec: str
    resume_session_id: str | None
    review_round: int | None
    retry_count: int | None

    @classmethod
    def for_session(
        cls,
        state: _pinned_state.PinnedState,
        stage: str,
        session: LockedSession,
        session_id: str | None,
    ) -> "_DevLaunch":
        """The launch of `session`'s command resuming `session_id`, at the round and retry `state` stands at."""
        review_round, retry_count = _run_requests.developer_attempt(state)
        return cls(
            stage=stage,
            backend=session.backend,
            agent_spec=session.spec,
            resume_session_id=session_id,
            review_round=review_round,
            retry_count=retry_count,
        )

    @property
    def fingerprint(self) -> str:
        """What a charge taken for this launch is recognized by (`_AgentRunRequest.fingerprint`)."""
        return self.tracked("", Path()).fingerprint

    def tracked(
        self, prompt: str, cwd: Path, extra_args: tuple[str, ...] = (),
    ) -> _run_requests._AgentRunRequest:
        """The tracked request this launch runs `prompt` in `cwd` as."""
        return _run_requests._AgentRunRequest(
            agent_role=_DEVELOPER,
            stage=self.stage,
            backend=self.backend,
            prompt=prompt,
            cwd=cwd,
            agent_spec=self.agent_spec,
            resume_session_id=self.resume_session_id,
            extra_args=extra_args,
            review_round=self.review_round,
            retry_count=self.retry_count,
        )


@dataclass(frozen=True)
class _DevRunRequest:
    """One coordinated developer run, as its caller builds it before the launch.

    The `budget` names the issue every charge, hold, and capture is taken on
    and the caller's own pinned state, and carries the launch a handed change
    request's developer is owed exactly once (`AgentRunBudget.owed`).
    `observe_issue` is handed the issue a live-pause reading fetched, where one
    was taken. `completion` is the road a report-producing caller froze
    (`completion_roads`); None captures nothing.
    """

    budget: _run_charge_state.AgentRunBudget
    worktree: Path
    prompt: DeveloperPrompt
    launch: _DevLaunch
    extra_args: tuple[str, ...]
    observe_issue: Callable[[Issue], None] | None = None
    completion: _roads.CompletionRoad | None = None


def _first_launch_fingerprint(state: _pinned_state.PinnedState, stage: str) -> str:
    """The fingerprint a resume over `state` charges its first attempt under, read without resuming.

    The session is the one that resume opens with, or a fresh one where it retires
    that first (`session._planned_dev_session`). A quota retirement the host still
    owes, which a resume tries to land ahead of that plan, is not read.
    """
    session, retired = _session._planned_dev_session(state)
    return _DevLaunch.for_session(state, stage, session, None if retired else session.session_id).fingerprint


def _is_incomplete_agy_result(backend: str, agent_result: AgentResult) -> bool:
    """True when an AGY run left tool steps unfinished, however its process ended."""
    return backend == _agent_backends.AGY and bool(agent_result.unfinished_steps)


def _should_recover_incomplete_agy(
    backend: str,
    agent_result: AgentResult,
    paused: bool,
    state: _pinned_state.PinnedState,
) -> bool:
    """Whether an incomplete AGY command outcome earns an immediate continuation.

    `paused` is the attempt's hold, an unresolved accounting included. An
    exhausted quota refuses the continuation whatever unfinished steps the run
    left beside the error: it would resume the conversation the quota just
    retired (`quota_retirement`), on an account that cannot run it until the
    reset. A returned id that `state` records as retired
    (`session_retirement._held_retirement`) earns none either.
    """
    if paused or not agent_result.invoked:
        return False
    if (
        is_shutdown_sweep_interrupted(agent_result)
        or agent_result.timed_out
        or _quota_retirement._quota_failure(agent_result)
    ):
        return False
    if not (_is_incomplete_agy_result(backend, agent_result) and agent_result.session_id):
        return False
    return agent_result.session_id not in _session_retirement._held_retirement(state)[0]


@dataclass(frozen=True)
class _DevRunCoordinator:
    _gh: _client.GitHubClient
    _run: _DevRunRequest

    def coordinate(self) -> tuple[AgentResult, bool]:
        launch = self._run.launch
        agent_result, paused = self._attempt(self._run.prompt, launch)
        if _should_recover_incomplete_agy(launch.backend, agent_result, paused, self._run.budget.state):
            log.info(
                "issue=#%d AGY run ended with unfinished tool steps on session %r; "
                "retrying once with command recovery prompt",
                self._run.budget.issue.number, agent_result.session_id,
            )
            return self._attempt(
                replace(self._run.prompt, text=_prompt_notes._DEVELOPER_AGY_RECOVERY_PROMPT),
                replace(launch, resume_session_id=agent_result.session_id),
            )
        return agent_result, paused

    def _attempt(self, prompt: DeveloperPrompt, launch: _DevLaunch) -> tuple[AgentResult, bool]:
        """Make one attempt as `launch`, unless a hold refuses it; the result, and whether it holds the tick."""
        if self._launch_held(launch):
            return _run_circuit._refused_run(), False
        road = self._run.completion
        asked = prompt if road is None else road.asked(prompt)
        agent_result = self._tracked(asked, launch)
        paused = self._paused(agent_result, launch)
        return agent_result, self._captures(agent_result, asked, launch) or paused

    def _tracked(self, asked: DeveloperPrompt, launch: _DevLaunch) -> AgentResult:
        """Put the attempt to the tracked run, which may refuse it, then frame the reply (`task_snapshots.receive`)."""
        run = self._run
        agent_result = _usage._run_agent_tracked(
            self._gh, run.budget, launch.tracked(asked.text, run.worktree, run.extra_args),
        )
        handoff = None if run.completion is None else run.completion.handoff
        return _task_snapshots.receive(agent_result, launch.stage, handoff, asked, run.budget.state)

    def _paused(self, agent_result: AgentResult, launch: _DevLaunch) -> bool:
        """Whether the return holds the tick before any capture: its quota retirement, its accounting, or a pause."""
        run = self._run
        return bool(
            self._held_on_quota(agent_result, launch.resume_session_id)
            or agent_result.unaccounted
            or _guards._paused_during_agent_run(self._gh, run.budget.issue, observe=run.observe_issue),
        )

    def _captures(self, agent_result: AgentResult, asked: DeveloperPrompt, launch: _DevLaunch) -> bool:
        """Whether the state is withheld once the road the caller froze was asked to capture the return.

        The capture records the conversation the coordinated run resumed
        (`completion_roads.Attempt.resumed`), which a continuation keeps
        though it is charged as a resume of the conversation it continues.
        """
        road = self._run.completion
        if road is None:
            return False
        budget = self._run.budget
        attempt = _roads.Attempt(agent_result, launch.agent_spec, asked, self._run.launch.resume_session_id)
        return road.captures(self._gh, budget.issue, budget.state, attempt)

    def _launch_held(self, launch: _DevLaunch) -> bool:
        """Whether a capture, a quota retirement, a withheld state, or the conversation it resumes refuses this launch.

        Asked before the circuit charges anything. Once whatever retirement was
        owed has landed on the tick's state, a resume of a
        conversation that state records as retired is refused too: only a
        plan made before the retirement landed still names it. An
        Antigravity launch -- the one backend whose failure record says
        whether a quota stopped it -- is asked last whether the host will arm
        it (`quota_retirement._armed`).
        """
        issue, state = self._run.budget.issue, self._run.budget.state
        if _completion_state.unresolved(state):
            log.warning(
                "issue=#%d holds a captured developer completion nothing has decided; refusing a launch "
                "that would run the developer again beside it", issue.number,
            )
            return True
        if _quota_retirement._holds_the_launch(self._gh, issue, state):
            return True
        if launch.resume_session_id in _session_retirement._held_retirement(state)[0]:
            log.warning(
                "issue=#%d refusing to resume dev session %r, which the pinned state records as retired",
                issue.number, launch.resume_session_id,
            )
            return True
        if launch.backend != _agent_backends.AGY:
            return False
        return not _quota_retirement._armed(self._gh, issue, launch.resume_session_id)

    def _held_on_quota(self, agent_result: AgentResult, launched: str | None) -> bool:
        """Retire the conversation an attempt ran -- `launched` where it names none -- if a quota stopped it.

        True where the retirement could not be confirmed, or the host would not
        settle it once it landed.
        """
        return not _quota_retirement._retire_quota_conversation(
            self._gh, self._run.budget.issue, self._run.budget.state, agent_result, launched,
        )


def _coordinate_developer_run(
    gh: _client.GitHubClient, run: _DevRunRequest,
) -> tuple[AgentResult, bool]:
    """Make a developer run's attempt and at most one continuation of an incomplete AGY one.

    Returns the last attempt's result and whether it holds the tick. The
    continuation is launched with the same issue budget, worktree, backend
    spec, extra arguments, stage, round, retry count, and road as the attempt
    before it, on the command recovery prompt, resuming the conversation that
    attempt returned. A second premature exit comes back as its structured
    failure, and a launch a hold refuses as the run circuit's own refusal,
    uncharged and not holding the tick.
    """
    return _DevRunCoordinator(gh, run).coordinate()
