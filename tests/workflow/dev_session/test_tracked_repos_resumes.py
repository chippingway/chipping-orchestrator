# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Developer-session tracked-repository prompt tests."""
from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from orchestrator import config
from orchestrator.agents import runner as _agent_runner
from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.workflow.dev_session import resume as _dev_resume, resume_request as _resume_request
from tests.workflow.stages import tracked_repos_test_support as support

_RESUME_ISSUE_NUMBER = 703


def _resume_seed(*, resume_count: int):
    github = support.FakeGitHubClient()
    issue = support.make_issue(
        _RESUME_ISSUE_NUMBER,
        label="in_review",
        body="implement the thing",
    )
    github.add_issue(issue)
    github.seed_state(
        _RESUME_ISSUE_NUMBER,
        dev_agent="claude",
        dev_session_id="live-sess",
        silent_park_count=0,
        dev_resume_count=resume_count,
    )
    return github, issue


def _resume_prompt(github, issue, *, threshold: int) -> str:
    run_mock = MagicMock(
        return_value=support._agent(session_id="fresh-sess", last_message="ok"),
    )
    state = github.read_pinned_state(issue)
    with (
        support._multi_repo(),
        patch.object(config, "DEV_SESSION_MAX_RESUMES", threshold),
        patch.object(_worktree_creation, "_ensure_worktree", support._fake_worktree),
        patch.object(_agent_runner, support._RUN_AGENT_ATTR, run_mock),
    ):
        _dev_resume._resume_dev_with_text(_resume_request._DevResumeRequest(
            github,
            support._TEST_SPEC,
            issue,
            state,
            "fix it",
        ))
    return support._prompt_of(run_mock)


class FreshRespawnTrackedReposTest(unittest.TestCase):
    """A transcript-less fresh respawn is re-grounded with the preamble, which
    carries the block exactly once; a true in-place resume sends the bare
    stage followup and stays block-free (no duplication on the live session)."""

    def test_fresh_respawn_carries_block_exactly_once(self) -> None:
        # Budget reached -> rotation fresh-spawns; the preamble re-grounds the
        # transcript-less agent AND carries the block. Exactly once: the bare
        # followup ("fix it") contributes no second copy.
        gh, issue = _resume_seed(resume_count=10)
        prompt = _resume_prompt(gh, issue, threshold=10)
        self.assertEqual(prompt.count(support._BLOCK_MARKER), 1)
        self.assertIn(support._OTHER_REPO_SLUG, prompt)
        # The preamble and the appended stage followup both survive.
        self.assertIn("resuming work on GitHub issue", prompt)
        self.assertTrue(prompt.rstrip().endswith("fix it"))

    def test_true_resume_followup_is_block_free(self) -> None:
        # Below budget -> resume in place. The live session already carries the
        # issue context in its transcript, so the bare followup is sent with no
        # re-grounding and -- crucially -- no tracked-repos block.
        gh, issue = _resume_seed(resume_count=1)
        prompt = _resume_prompt(gh, issue, threshold=10)
        self.assertEqual(prompt, "fix it")
        self.assertNotIn(support._BLOCK_MARKER, prompt)
