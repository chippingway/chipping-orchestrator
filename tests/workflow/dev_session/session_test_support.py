# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Shared fixtures and protocol values for the tests of a developer session's resumes and rotations."""

from __future__ import annotations

from unittest import mock

from orchestrator import config
from orchestrator.agents import runner as _agent_runner
from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.github import labels as _labels
from orchestrator.workflow.dev_session import resume as _dev_resume, resume_request as _resume_request
from tests.support import fakes
from tests.workflow import fixtures
from tests.workflow.stages import implementing_fixing_test_cases

MagicMock = mock.MagicMock
patch = mock.patch

FakeComment = fakes.FakeComment
FakeGitHubClient = fakes.FakeGitHubClient
FakeLabel = fakes.FakeLabel
FakeUser = fakes.FakeUser
make_issue = fakes.make_issue
IssueScenario = implementing_fixing_test_cases.IssueScenario

BACKEND_CLAUDE = fixtures.BACKEND_CLAUDE
BACKEND_CODEX = fixtures.BACKEND_CODEX
LABEL_DOCUMENTING = fixtures.LABEL_DOCUMENTING
LABEL_IMPLEMENTING = fixtures.LABEL_IMPLEMENTING
PAUSED_LABEL = _labels.PAUSED_LABEL
LABEL_RESOLVING_CONFLICT = fixtures.LABEL_RESOLVING_CONFLICT
LABEL_VALIDATING = fixtures.LABEL_VALIDATING
_FAKE_WT = fixtures._FAKE_WT
_PatchedWorkflowMixin = fixtures._PatchedWorkflowMixin
_TEST_SPEC = fixtures._TEST_SPEC
_agent = fixtures._agent
_reported = fixtures._reported

KEY_AWAITING_HUMAN = "awaiting_human"
KEY_DEV_AGENT = "dev_agent"
KEY_DEV_RESUME_COUNT = "dev_resume_count"
KEY_DEV_SESSION_ID = "dev_session_id"
KEY_LAST_ACTION_COMMENT_ID = "last_action_comment_id"
KEY_SILENT_PARK_COUNT = "silent_park_count"

ENSURE_WORKTREE = "_ensure_worktree"
RUN_AGENT = "run_agent"

# The owners the checkout and the spawn answer on, so a sibling module patches
# the module the session calls.
agent_runner = _agent_runner
worktree_creation = _worktree_creation
RESUME_SESSION_ID = "resume_session_id"

POISONED_SESSION = "poisoned-sess"
FRESH_SESSION = "fresh-sess"
LIVE_SESSION = "live-sess"

IMPLEMENT_PROMPT_FRAGMENT = "implement the thing"
FIX_PROMPT_FRAGMENT = "fix it"
RESUME_PROMPT_FRAGMENT = "resuming work on GitHub issue"
PROMPT_TOO_LONG_MESSAGE = "Prompt is too long"
STALE_SESSION_STDERR = "Error: No conversation found with session ID: poisoned-sess\n"
DEFAULT_SESSION = "sess-1"
DEV_SESSION = "dev-sess"
DONE_MESSAGE = _reported("done")
OK_MESSAGE = _reported("ok")
RESUME_TEXT = "go"

SILENT_SESSION_ISSUE = 950
STALE_SESSION_ISSUE = 960
OVERFLOW_SESSION_ISSUE = 961
PROACTIVE_SESSION_ISSUE = 962
PREAMBLE_ISSUE = 963
MISSING_SESSION_ISSUE = 964
EMPTY_SESSION_RESULT_ISSUE = 965
HIGH_RESUME_COUNT = 99

CONTINUE_COMMAND = "/orchestrator continue"
GUIDANCE_REPLY = "use sqlite for the cache"
TRUSTED_AUTHOR = "geserdugarov"
CONTINUE_PR_NUMBER = 4711
PARKED_WATERMARK = 9000
FIRST_REPLY_ID = 9100


class _SilentSessionFixtureMixin(_PatchedWorkflowMixin):
    def _seeded_issue(self, *, silent_park_count: int):
        gh = FakeGitHubClient()
        issue = make_issue(SILENT_SESSION_ISSUE, label=LABEL_IMPLEMENTING)
        gh.add_issue(issue)
        gh.seed_state(
            SILENT_SESSION_ISSUE,
            dev_agent=BACKEND_CLAUDE,
            dev_session_id=POISONED_SESSION,
            silent_park_count=silent_park_count,
        )
        return gh, issue


class _StaleSessionFixtureMixin(_PatchedWorkflowMixin):
    def _seeded_issue(self, *, dev_agent: str = BACKEND_CLAUDE, **records):
        gh = FakeGitHubClient()
        issue = make_issue(STALE_SESSION_ISSUE, label=LABEL_RESOLVING_CONFLICT)
        gh.add_issue(issue)
        gh.seed_state(
            STALE_SESSION_ISSUE,
            dev_agent=dev_agent,
            dev_session_id=POISONED_SESSION,
            silent_park_count=0,
            **records,
        )
        return gh, issue


class _OverflowSessionFixtureMixin(_PatchedWorkflowMixin):
    def _seeded_issue(self, *, dev_agent: str = BACKEND_CLAUDE):
        gh = FakeGitHubClient()
        issue = make_issue(OVERFLOW_SESSION_ISSUE, label=LABEL_IMPLEMENTING)
        gh.add_issue(issue)
        gh.seed_state(
            OVERFLOW_SESSION_ISSUE,
            dev_agent=dev_agent,
            dev_session_id=POISONED_SESSION,
            silent_park_count=0,
        )
        return gh, issue


class _ProactiveSessionFixtureMixin(_PatchedWorkflowMixin):
    def _seeded_issue(
        self,
        *,
        resume_count: int = 0,
        dev_agent: str = BACKEND_CLAUDE,
        sid: str | None = LIVE_SESSION,
        **records,
    ):
        gh = FakeGitHubClient()
        issue = make_issue(
            PROACTIVE_SESSION_ISSUE,
            label="in_review",
            body=IMPLEMENT_PROMPT_FRAGMENT,
        )
        gh.add_issue(issue)
        gh.seed_state(
            PROACTIVE_SESSION_ISSUE,
            dev_agent=dev_agent,
            dev_session_id=sid,
            silent_park_count=0,
            dev_resume_count=resume_count,
            **records,
        )
        return gh, issue

    def _run_resume(self, gh, issue, *, fake_run, threshold):
        state = gh.read_pinned_state(issue)
        with (
            patch.object(config, "DEV_SESSION_MAX_RESUMES", threshold),
            patch.object(
                _worktree_creation, ENSURE_WORKTREE, return_value=_FAKE_WT,
            ),
            patch.object(_agent_runner, RUN_AGENT, fake_run),
        ):
            _, agent_result, _ = _dev_resume._resume_dev_with_text(_resume_request._DevResumeRequest(
                gh,
                _TEST_SPEC,
                issue,
                state,
                FIX_PROMPT_FRAGMENT,
            ))
        return state, agent_result
