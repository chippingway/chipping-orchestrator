# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which developer prompts end on the task snapshot request, and how the line it teaches reads once filled in.

The first implementation, a human reply's resume, an `/orchestrator continue`
retry, the fresh conversation a lost one is replaced with, and an Antigravity
command recovery each hand the agent a prompt ending on the request, once. A
road other than the implementing two hands its prompt on as it was built,
except that a prompt delivering a reviewer's change request ends, on every
road, on the request to score its items.
"""
from __future__ import annotations

import json
import unittest

from orchestrator.agents.models import ToolLifecycle
from orchestrator.observability.analytics.observations import assessments, attachments
from orchestrator.workflow.engine import (
    completion_routes as _routes,
    developer_reply,
    prompt_inputs,
    prompt_notes,
    report_outcome_models as _outcomes,
)
from tests.support.fakes import FakeGitHubClient, make_issue
from tests.workflow.dev_session import (
    held_capture_test_support as _held,
)
from tests.workflow.fixtures import LABEL_IMPLEMENTING, _agent
from tests.workflow.stages.implementing import (
    report_test_support as _support,
    retry_test_support as _retry,
)

_NOTE = prompt_notes._TASK_SNAPSHOT_NOTE

_RUN_AGENT = "run_agent"

_PROMPT = "Implement the issue."

_QUESTION = "Which flag should the CLI take?"

_DESCRIPTION = 'Add a "--short" flag to the CLI.'

_ASKING = frozenset((_routes.CompletionRoute.IMPLEMENTATION, _routes.CompletionRoute.RESUME))

_CONVERSATION = "agy-convo"

_UNFINISHED = (ToolLifecycle(step_index=1, tool_name="run_command", state="ACTIVE"),)


def _filled(description: str) -> str:
    """The line the request teaches, `description` written in as the JSON string it asks for."""
    return attachments.TASK_SNAPSHOT_TEMPLATE.replace('"<one or two sentences>"', json.dumps(description))


def _prompts(*ticks: dict) -> list[str]:
    """Every prompt the agent was handed over `ticks`, in launch order."""
    return [launch.args[1] for tick in ticks for launch in tick[_RUN_AGENT].call_args_list]


class RequestTextTest(unittest.TestCase):
    """What the request asks for, and where each road puts it."""

    def test_the_filled_line_is_read_as_a_snapshot(self) -> None:
        line = _filled(_DESCRIPTION)
        public, attachment = developer_reply.read_return(
            f"{line}\n{_support.ready_message()}", None,
        )
        self.assertEqual(attachments.read_task_snapshot(attachment).description, _DESCRIPTION)
        self.assertNotIn(line, public.text)
        self.assertIsInstance(public.outcome, _outcomes._ReadyReport)

    def test_it_teaches_that_line_within_the_bound(self) -> None:
        self.assertIn(f"\n\n  {attachments.TASK_SNAPSHOT_TEMPLATE}\n\n", _NOTE)
        self.assertIn(f"at most {attachments.DESCRIPTION_REQUEST_CHARS} characters", _NOTE)
        self.assertIn("ABOVE your report outcome", _NOTE)
        self.assertIn("on a line of its own outside any code fence or quote", _NOTE)

    def test_only_the_implementing_roads_ask(self) -> None:
        prompt = prompt_inputs.DeveloperPrompt(_PROMPT, "abc")
        for route in _routes.CompletionRoute:
            with self.subTest(route=route):
                asked = _held.road(_held.ISSUE, route).asked(prompt)
                expected = f"{_PROMPT}\n\n{_NOTE}" if route in _ASKING else _PROMPT
                self.assertEqual((asked.text, asked.requirements_revision), (expected, "abc"))

    def test_every_road_asks_for_delivered_scores(self) -> None:
        delivered = assessments.DeliveredFindings("review", 2)
        prompt = prompt_inputs.DeveloperPrompt(_PROMPT, "abc", delivered)
        note = prompt_notes._finding_assessments_note(delivered.count)
        self.assertIn("items 1 to 2, and only those", note)
        self.assertIn(f"here:\n\n  {assessments.TEMPLATE}\n\n", note)
        for route in _routes.CompletionRoute:
            with self.subTest(route=route):
                asked = _held.road(_held.ISSUE, route).asked(prompt)
                self.assertEqual(asked.findings, delivered)
                self.assertEqual(asked.text.count(note), 1)
                self.assertTrue(asked.text.endswith(note))


class NamedPromptsTest(unittest.TestCase, _support._ReportDeliveryMixin):
    """Each named prompt as the implementing handler hands it to the agent."""

    def test_a_spawn_and_a_reply_resume(self) -> None:
        github, issue = self.seeded()
        spawned = self._run_implementing(
            github, issue, run_agent=_agent(session_id=_support.DEV_SESSION, last_message=_QUESTION),
            has_new_commits=False,
        )
        _support.replies(github, issue, "Use the short flag.")
        resumed = self.deliver(github, issue, _support.ready_message())
        prompts = _prompts(spawned, resumed)
        self.assertEqual(len(prompts), 2)
        self._each_asks_once(prompts)

    def test_a_continue_retry_and_its_replacement(self) -> None:
        # The retry resumes a conversation its CLI lost, so the same tick
        # replaces it with a fresh one, re-grounded on the retry's prompt.
        github, issue = self.seeded()
        self._run_implementing(
            github, issue, run_agent=_agent(session_id=_retry.POISONED_SESSION, last_message="", timed_out=True),
            has_new_commits=False,
        )
        _support.replies(github, issue, "/orchestrator continue")
        retried = self._run_implementing(github, issue, run_agent=[
            _agent(session_id="", last_message="", stderr=_retry.STALE_SESSION_STDERR),
            _agent(session_id=_retry.FRESH_SESSION, last_message=_QUESTION),
        ], has_new_commits=False)
        prompts = _prompts(retried)
        self.assertEqual(len(prompts), 2)
        for prompt in prompts:
            self.assertIn(prompt_notes._DEVELOPER_CONTINUE_RETRY_PROMPT, prompt)
        self._each_asks_once(prompts)

    def test_an_antigravity_command_recovery(self) -> None:
        github = FakeGitHubClient()
        issue = make_issue(_held.ISSUE, label=LABEL_IMPLEMENTING)
        github.add_issue(issue)
        github.seed_state(issue.number, dev_agent="agy")
        recovered = self._run_implementing(github, issue, run_agent=[
            _agent(session_id=_CONVERSATION, last_message="", exit_code=1, unfinished_steps=_UNFINISHED),
            _agent(session_id=_CONVERSATION, last_message=_QUESTION),
        ], has_new_commits=False)
        prompts = _prompts(recovered)
        self.assertTrue(prompts[1].startswith(prompt_notes._DEVELOPER_AGY_RECOVERY_PROMPT))
        self._each_asks_once(prompts)

    def _each_asks_once(self, prompts: list[str]) -> None:
        for prompt in prompts:
            with self.subTest(prompt=prompt[:60]):
                self.assertEqual(prompt.count(_NOTE), 1)
                self.assertTrue(prompt.endswith(_NOTE))
