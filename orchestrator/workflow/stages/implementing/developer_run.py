# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One coordinated developer run, and the identity each of its attempts is charged under.

Every developer attempt -- the first implementation's spawn and each attempt a
resume makes (`execution`) -- is one coordinated run, handed over as one
`_DevRunRequest`: the budget it is charged against, the checkout, the prompt,
the launch identity, and the options that shape the run, as named fields, so
an input mistyped by one caller fails where the request is built.

What an attempt is charged under is spelled once (`_DevLaunch`): the fields
its fingerprint names beside its role, which the launch builds its tracked
request from and a reader asking which launch a resume over the pinned state
would charge -- a handed change request's recovery telling that developer's
charge from another road's -- reads without resuming
(`_first_launch_fingerprint`).

The order of effects around each attempt is the contract. Its launch holds
are asked first, then the run circuit charges and runs it
(`usage._run_agent_tracked`); on its return `task_snapshots.receive` frames the
public reply and sends any supplied attachment from an eligible invocation to
the recorder, beside the change request the attempt's prompt delivered; then
quota retirement, the live-pause reading, and the completion capture.

A conversation an exhausted account quota stopped is retired as the attempt
returns (`quota_retirement`), ahead of its pause check: a tick that writes
nothing still never resumes it, and the post-run persistence refuses to pin it
again. One the comment would not take answers paused too, so the tick is held
as a pause holds it, and every launch after it -- a restarted poller's
included -- is refused with the run circuit's own answer until a later reading
lands it. A resume of a conversation the tick's state records as retired,
which only a plan made before that retirement landed can still name, is
refused the same way, and so is an Antigravity launch the host will not first
record as owing its conversation's retirement -- the record its return clears
where no quota stopped it.

A report-producing caller freezes its road on the request (`completion`), and
every attempt is asked of it behind that attempt's accounting, quota
retirement, and live-pause reading (`completion_roads`): one that finished on
its road's report is captured whole as it returns, the poisoned attempt and
an incomplete Antigravity exit never, so the report survives the hold the
pause reading decided, and a capture that did not settle holds the tick as a
pause does. A capture nothing has decided yet holds every later launch.
Each attempt is launched on the prompt its road hands it (`asked`), which on
an implementing road ends on the task snapshot request, and on one delivering
a change request -- its Antigravity continuation's too -- on the score request.
"""
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from github.Issue import Issue

from orchestrator.agents.models import AgentResult, is_shutdown_sweep_interrupted
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.observability.usage import protocol as _protocol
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
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

# The role every attempt here is charged as, and the pinned field naming the
# round it is charged at.
_DEVELOPER = "developer"

_REVIEW_ROUND = "review_round"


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
        return cls(
            stage=stage,
            backend=session.backend,
            agent_spec=session.spec,
            resume_session_id=session_id,
            review_round=state.get(_REVIEW_ROUND, 0),
            retry_count=state.get(_state._RETRY_COUNT),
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
    `pause_guard` asks every attempt whether a pause landed while it ran, and
    `observe_issue` is handed the issue that reading fetched. `completion` is
    the road a report-producing caller froze (`completion_roads`); None
    captures nothing.
    """

    budget: _run_charge_state.AgentRunBudget
    worktree: Path
    prompt: DeveloperPrompt
    launch: _DevLaunch
    extra_args: tuple[str, ...]
    pause_guard: bool
    observe_issue: Callable[[Issue], None] | None = None
    completion: _roads.CompletionRoad | None = None


def _first_launch_fingerprint(state: _pinned_state.PinnedState, stage: str) -> str:
    """The fingerprint a resume over `state` charges its first attempt under, read without resuming.

    The session is the one that resume opens with, retired where its budget or
    silent streak is spent (`session._planned_dev_session`), so a reader can
    tell a charge that launch took from another road's.
    """
    session, retired = _session._planned_dev_session(state)
    return _DevLaunch.for_session(state, stage, session, None if retired else session.session_id).fingerprint


def _is_incomplete_agy_result(backend: str, agent_result: AgentResult) -> bool:
    """True when an AGY run completed its process with unfinished tool steps."""
    return backend == _protocol.AGY and bool(agent_result.unfinished_steps)


def _should_recover_incomplete_agy(
    backend: str,
    agent_result: AgentResult,
    paused: bool,
    state: _pinned_state.PinnedState,
) -> bool:
    """Whether an incomplete AGY command outcome earns an immediate continuation.

    Stops recovery on a freshly observed pause or an attempt whose accounting
    is unresolved (both answered `paused`), a launch the run circuit
    refused, a shutdown sweep interruption, a process timeout, an exhausted
    account quota, a missing recorded conversation id, an outcome that is
    non-AGY or normally completed, or a conversation `state` records as retired
    (`session_retirement._held_retirement`). The quota stops it whatever
    unfinished steps it left beside the error: the continuation would resume
    the conversation the quota just retired (`quota_retirement`), on an account
    that cannot run it until the reset. The last is a fresh run handing a
    failed conversation's id back: continuing it would resume the very
    conversation the post-run pin then refuses, with the recovery still owed.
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
        """Charge and run the attempt, then frame its public reply and record what it attached."""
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
            or (
                run.pause_guard
                and _guards._paused_during_agent_run(self._gh, run.budget.issue, observe=run.observe_issue)
            ),
        )

    def _captures(self, agent_result: AgentResult, asked: DeveloperPrompt, launch: _DevLaunch) -> bool:
        """Whether the road the caller froze captures the return and holds the tick for it; False with no road.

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
        """Whether this launch is not to be made: for a capture, a quota retirement, or the conversation it resumes.

        Answered with the run circuit's own refusal (`_refused_run`), which
        every caller already returns on without writing, and asked before the
        circuit charges anything: no run was made. A captured completion
        nothing has decided yet -- pending, or claimed in a shape nobody can
        read -- holds every launch (`completion_state.unresolved`): the run
        would repeat work the capture holds, and its return could not be
        captured beside it. A quota retirement no
        commit has confirmed, or the host still owes, holds it, and a tick
        whose state is withheld makes no launch at all, even where a later
        attempt lands the retirement (`quota_retirement._holds_the_launch`).
        Once whatever was owed has landed on the tick's state, a resume of a
        conversation that state records as retired is refused too: only a
        plan made before the retirement landed still names it, and the run
        would be the very conversation the record retires. Last, an
        Antigravity launch -- the one backend whose failure record says
        whether a quota stopped it -- owes the retirement of the conversation
        it runs on the host before it is made (`quota_retirement._armed`), and
        is held where the host will not take that.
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
        if launch.backend != _protocol.AGY:
            return False
        return not _quota_retirement._armed(self._gh, issue, launch.resume_session_id)

    def _held_on_quota(self, agent_result: AgentResult, launched: str | None) -> bool:
        """Retire the conversation an attempt ran -- `launched` where it names none -- if a quota stopped it.

        Asked of every attempt as it returns, ahead of its pause check: a
        caller honoring a pause writes nothing, which is why the retirement
        lands apart from that caller's write. True where it could not be
        confirmed, which holds the tick exactly as a live pause does -- the
        caller writing nothing over the comment the commit was refused on.
        """
        return not _quota_retirement._retire_quota_conversation(
            self._gh, self._run.budget.issue, self._run.budget.state, agent_result, launched,
        )


def _coordinate_developer_run(
    gh: _client.GitHubClient, run: _DevRunRequest,
) -> tuple[AgentResult, bool]:
    """Execute a developer run with bounded AGY command continuation.

    Recognizes the structured AGY incomplete-command outcome and permits at
    most one immediate automatic continuation of the recorded conversation.
    The continuation prompt instructs AGY to inspect the interrupted command,
    rerun cancelled or partial verification where needed, and continue the
    current implementation or fix rather than treating prior output as success.

    The continuation invokes `_run_agent_tracked` with the same issue budget,
    worktree, backend spec, extra arguments, stage attribution, round, and
    retry count as the attempt before it, resuming the conversation that
    attempt returned. A missing or retired conversation, timeout, shutdown
    interruption, never-invoked run-budget refusal, exhausted account quota,
    or freshly observed pause stops recovery.
    A second premature exit returns the structured failure for the caller to park.
    No loop or direct backend/subprocess call is made.

    Each attempt is its own invocation, accounted as it returns at the tracked
    boundary (`usage._run_agent_tracked`), so the first of two attempts is
    counted though only the second is handed back. An attempt whose accounting
    is unresolved (`AgentResult.unaccounted`) answers held, as a live pause
    does: no continuation is made behind it, and the caller disposes of
    nothing.

    Every attempt -- the first and the continuation -- is the developer result
    boundary an account quota is decided at: the conversation the attempt ran,
    or the one it was launched to resume where the failure named none, is
    retired durably before the attempt is handed back (`quota_retirement`), so
    no later launch on any road resumes it and neither post-run persistence
    pins it again. A retirement the comment would not take answers paused,
    withholding the caller's state from its whole-state write, and is owed
    from a record the host keeps: each launch made here after it answers the
    run circuit's refusal, uncharged, until the retirement lands -- and on a
    tick whose state is withheld, after it lands too. So does a resume of a
    conversation the state records as retired, and an Antigravity launch the
    host will not first record as owing the retirement of the conversation it
    runs, which the attempt's return clears where no quota stopped it.

    A caller on a report-producing road hands the road it froze before the
    launch (`completion`): every attempt, behind its quota retirement and
    pause check, is asked of it, so the one that finished on the road's
    report is captured with the command, prompt, and conversation it ran as
    -- a continuation keeping the road it continues -- and a capture that did
    not settle answers held. Any launch while a capture nothing has decided
    stands is refused the same way, uncharged.
    """
    return _DevRunCoordinator(gh, run).coordinate()
