# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The shared developer coordinator capturing each actual attempt on the road its caller froze.

Every attempt is accounted as it returns, and only one that finished on its
road's report is captured: an Antigravity exit with unfinished steps and a
poisoned conversation's failure earn their accounting alone, while the
continuation or the fresh retry behind them is captured on the same road,
with its own charge, the prompt it was handed, and the command that ran it.
A capture holds every later developer launch until something decides it,
and one sent and never confirmed holds the tick as a live pause does.
"""
from __future__ import annotations

import contextlib
import hashlib
from unittest import TestCase, main, mock

from orchestrator.agents.models import ToolLifecycle
from orchestrator.observability.analytics import settings as analytics_settings
from orchestrator.settings import agent_backends as _agent_backends
from orchestrator.workflow.engine import (
    completion_routes as _routes,
    content_hash as _content_hash,
    guards as _guards,
    prompt_inputs as _inputs,
    prompt_notes as _prompt_notes,
    run_charge_state as _run_charge_state,
)
from orchestrator.workflow.stages.implementing import (
    developer_run as _developer_run,
    resume as _resume,
    resume_request as _resume_request,
)
from tests.support import fakes, task_snapshots
from tests.workflow.fixtures import _FAKE_WT, _TEST_SPEC, _agent, _reported, accounted
from tests.workflow.stages.implementing import held_capture_test_support as _held

_ISSUE = 742
_PROMPT = _inputs.DeveloperPrompt("Implement the issue.", None)
_SPEC = "claude --model claude-opus-5-5"
_AGY_SPEC = "agy:gemini-3.8-flash"
_POISONED = "poisoned-sess"
_FRESH = "fresh-sess"
_CONVERSATION = "agy-convo"
_RESUMED = "agy-resumed"
# The seams the runs here stand on, patched on their defining owners.
_RUNNER = "orchestrator.agents.runner.run_agent"
_HEAD = "orchestrator.git.verification.probes._head_sha"
_ENSURE_WORKTREE = "orchestrator.git.worktrees.creation._ensure_worktree"

# What a run that finished on its report, and an Antigravity exit that left
# a command running, come back as.
_ATTACHMENT = task_snapshots.snapshot_line()
_FINISHED = f"{_ATTACHMENT}\n{_reported()}"
_UNFINISHED = (ToolLifecycle(step_index=1, tool_name="run_command", state="ACTIVE"),)

# The digest of the prompt an Antigravity continuation on the first
# implementation's road is handed: the recovery, and the task snapshot request
# that road asks every attempt.
_RECOVERY_PROMPT = hashlib.sha256(
    f"{_prompt_notes._DEVELOPER_AGY_RECOVERY_PROMPT}\n\n{_prompt_notes._TASK_SNAPSHOT_NOTE}".encode(),
).hexdigest()



def _launch(backend: str, spec: str, resumed: str | None = None) -> _developer_run._DevLaunch:
    """An implementing launch of `spec` on `backend`, resuming `resumed`, at round 0 with no retry counted."""
    return _developer_run._DevLaunch(
        stage="implementing", backend=backend, agent_spec=spec, resume_session_id=resumed,
        review_round=0, retry_count=None,
    )


# The fresh Claude launch a coordinated run here makes unless a case names
# another, and the fresh Antigravity one a case continues.
_LAUNCH = _launch("claude", _SPEC)
_AGY_LAUNCH = _launch(_agent_backends.AGY, _AGY_SPEC)


class CapturedAttemptTest(TestCase):
    """One issue's coordinated developer runs, each attempt's capture read back off its pinned comment."""

    def setUp(self) -> None:
        self.sink = self.enterContext(task_snapshots.collection(True))
        self.enterContext(mock.patch.object(analytics_settings, "ANALYTICS_LOG_PATH", self.sink))
        self.github = fakes.FakeGitHubClient()
        self.issue = fakes.make_issue(_ISSUE, label="workflow:implementing")
        self.github.add_issue(self.issue)
        self.github.seed_state(_ISSUE, dev_agent=_SPEC, dev_session_id=_POISONED)
        self.state = self.github.read_pinned_state(self.issue)

    def test_an_eligible_continuation_is_captured(self) -> None:
        # The first exit left a command running: accounted, never captured.
        # Its continuation finishes on the report, and is captured on the
        # first implementation's road under its own charge, with the recovery
        # prompt it was handed and the command that ran it -- a continuation
        # of the fresh conversation the spawn opened, resuming none before it.
        capture = _held.road(_ISSUE, _routes.CompletionRoute.IMPLEMENTATION)
        revision = _content_hash._compute_user_content_hash(self.issue, set())
        continued, paused = self._coordinated(
            _continued(),
            launch=_AGY_LAUNCH,
            completion=capture,
            prompt=_inputs.DeveloperPrompt(_PROMPT.text, revision),
        )
        captured = _held.capture_of(self.github.pinned_data(_ISSUE))
        self.assertEqual(
            (
                paused,
                captured.invocation,
                captured.run.command,
                captured.run.prompt_revision,
                captured.run.resumed,
            ),
            (False, continued.invocation, _AGY_SPEC, _RECOVERY_PROMPT, None),
        )
        self.assertEqual(accounted(self.github.pinned_data(_ISSUE)), (2, 2))
        _assert_attempt_snapshot(self, captured.invocation, revision, capture.handoff.requirements_revision)

    def test_a_continuation_records_the_run_resumed(self) -> None:
        # The run resumed one conversation and its first exit handed back
        # another: the continuation is charged as, and runs, a resume of the
        # conversation that exit returned, while its capture records the
        # conversation the coordinated run resumed.
        _returned, paused = self._coordinated(
            _continued(), launch=_launch(_agent_backends.AGY, _AGY_SPEC, _RESUMED), completion=_held.road(_ISSUE),
        )
        spawned = [
            event["session_id"] for event in self.github.recorded_events if event["event"] == "agent_spawn"
        ]
        resumed = _held.capture_of(self.github.pinned_data(_ISSUE)).run.resumed
        self.assertEqual((paused, spawned, resumed), (False, [_RESUMED, _CONVERSATION], _RESUMED))

    def test_only_the_fresh_retry_is_captured(self) -> None:
        # Resuming the pinned conversation fails as one the backend lost:
        # accounted, never captured. The fresh retry it buys reports, and is
        # captured on the resume's road as the fresh conversation it opened.
        capture = _held.road(_ISSUE)
        edits = _EditedRetry(self.github)
        with _seams(edits.attempts), mock.patch(_ENSURE_WORKTREE, return_value=_FAKE_WT):
            _resume._resume_dev_with_text(_resume_request._DevResumeRequest(
                self.github, _TEST_SPEC, self.issue, self.state, "go on", completion=capture, pause_guard=True,
            ))
        captured = _held.capture_of(self.github.pinned_data(_ISSUE))
        self.assertEqual(
            (edits.attempts.call_count, captured.invocation.ordinal, captured.session_id, captured.run.resumed),
            (2, 2, _FRESH, None),
        )
        self.assertEqual(accounted(self.github.pinned_data(_ISSUE)), (2, 2))
        prompts = [call.args[1] for call in edits.attempts.call_args_list]
        self.assertEqual(prompts[0], f"go on\n\n{_prompt_notes._TASK_SNAPSHOT_NOTE}")
        self.assertEqual(
            captured.run.prompt_revision,
            hashlib.sha256(prompts[1].encode()).hexdigest(),
        )
        for expected in edits.handed:
            self.assertIn(expected, prompts[1])
        _assert_attempt_snapshot(self, captured.invocation, edits.revision, capture.handoff.requirements_revision)

    def test_a_held_capture_holds_every_later_launch(self) -> None:
        # The report is captured though a live pause holds its return, and
        # the pause read as the run returned is the one answered. Nothing
        # decided that capture yet, so the next launch -- on any road -- is
        # refused uncharged rather than run beside it.
        with mock.patch.object(_guards, "_paused_during_agent_run", return_value=True):
            _held_return, paused = self._coordinated(
                [_agent(session_id=_FRESH, last_message=_FINISHED)], pause_guard=True, completion=_held.road(_ISSUE),
            )
        refused, _refusal = self._coordinated([_agent(session_id=_FRESH, last_message=_FINISHED)])
        pinned = self.github.pinned_data(_ISSUE)
        self.assertEqual(
            (paused, pinned[_held.CAPTURED]["stage"], refused.invoked, accounted(pinned)),
            (True, _held.PENDING, False, (1, 1)),
        )

    def test_an_unconfirmed_capture_holds_the_tick(self) -> None:
        # The capture landed and its answer was lost: nothing can say it did
        # until a reading, so the attempt answers held and the caller's state
        # is withheld from every whole-state write, though nothing paused it.
        losing = mock.patch.object(self.github, "edit_pinned_state", _LosesTheCapture(self.github))
        with losing:
            _finished, paused = self._coordinated(
                [_agent(session_id=_FRESH, last_message=_FINISHED)], completion=_held.road(_ISSUE),
            )
        self.github.pinned_failures.lost.discard(_ISSUE)
        captured = _held.capture_of(self.github.pinned_data(_ISSUE))
        held = (paused, self.state.withheld, captured.stage)
        self.assertEqual(held, (True, True, _held.PENDING))

    def _coordinated(self, attempts: list, **options):
        """Coordinate one developer run whose processes come back as `attempts`, the checkout on HEAD_AFTER_RUN."""
        run = {
            "budget": _run_charge_state.AgentRunBudget(issue=self.issue, state=self.state),
            "worktree": _FAKE_WT, "prompt": _PROMPT, "launch": _LAUNCH, "extra_args": (), "pause_guard": True,
        }
        with _seams(mock.MagicMock(side_effect=attempts)):
            return _developer_run._coordinate_developer_run(
                self.github, _developer_run._DevRunRequest(**{**run, **options}),
            )

def _seams(attempts: mock.MagicMock) -> contextlib.ExitStack:
    """The runner answering as `attempts`, and the checkout's head the commit the run left."""
    seams = contextlib.ExitStack()
    seams.enter_context(mock.patch(_RUNNER, attempts))
    seams.enter_context(mock.patch(_HEAD, return_value=_held.SOURCE))
    return seams


def _continued() -> list:
    """An Antigravity exit that left a command running, and the continuation behind it finishing on the report."""
    return [
        _agent(session_id=_CONVERSATION, last_message=_ATTACHMENT, exit_code=1, unfinished_steps=_UNFINISHED),
        _agent(session_id=_CONVERSATION, last_message=_FINISHED),
    ]


def _assert_attempt_snapshot(case, source, revision: str, report_revision: str) -> None:
    recorded = task_snapshots.observations(case.sink)
    case.assertEqual(len(recorded), 1)
    snapshot = recorded[0]
    case.assertNotEqual(revision, report_revision)
    case.assertEqual(snapshot["event"], "task_snapshot")
    case.assertEqual(snapshot["source"]["ordinal"], source.ordinal)
    case.assertEqual(snapshot["requirements_revision"], revision)
    case.assertEqual(
        snapshot["task_ref"], f"{source.repo}#{source.issue}@{report_revision}",
    )


class _EditedRetry:
    """The server-side issue moves once during each agent attempt."""

    handed = ("Include archived records", "Export archives on request.", "Keep the default export unchanged.")

    def __init__(self, github) -> None:
        self.github = github
        title, body, reply = self.handed
        comments = [fakes.FakeComment(_ISSUE, reply)]
        self.issue = fakes.make_issue(_ISSUE, title=title, body=body, comments=comments)
        self.revision = _content_hash._compute_user_content_hash(self.issue, set())
        self.attempts = mock.MagicMock(side_effect=self.replies())

    def replies(self):
        self.github.add_issue(self.issue)
        yield _agent(
            session_id="", last_message=_ATTACHMENT, exit_code=1,
            stderr=f"No conversation found with session ID: {_POISONED}",
        )
        self.issue.body = "Use a different export format."
        self.issue.comments[0].body = "Change the default too."
        yield _agent(session_id=_FRESH, last_message=_FINISHED)


class _LosesTheCapture:
    """The strict edit, its answer lost for the one that lands the capture."""

    def __init__(self, github) -> None:
        self._github = github

    def __call__(self, issue, state, *, over: dict):
        """Send the edit, its answer lost where it is the capture's."""
        if state.get(_held.CAPTURED) != over.get(_held.CAPTURED):
            self._github.pinned_failures.lost.add(issue.number)
        return type(self._github).edit_pinned_state(self._github, issue, state, over=over)


if __name__ == "__main__":
    main()
