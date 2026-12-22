# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The identity a developer launch is charged under, as a charge reserved before it recognizes it.

The run circuit reuses a charge it reserved and never started only for a
launch carrying the very fingerprint the charge names. The digest is spelled
here apart from the owner that builds it -- the role, the stage, the backend
and the command, the conversation resumed, the round (0 where none is
recorded) and the retry count (none where none is recorded) -- so a charge
reserved under it is recognized by the resume that launches, and by the
reader asking which launch a resume over the comment would charge.
"""
from __future__ import annotations

import hashlib
from unittest import TestCase, main, mock

from orchestrator.workflow.stages.implementing import (
    developer_run as _developer_run,
    resume as _resume,
    resume_request as _resume_request,
)
from tests.support import fakes
from tests.workflow.engine import run_budget_test_support as _budget
from tests.workflow.fixtures import _FAKE_WT, _TEST_SPEC, _agent

_ISSUE = 2609
_SPEC = "claude --model claude-opus-5-5"
_PINNED = "dev-sess-7"
_RUNNER = "orchestrator.agents.runner.run_agent"
_ENSURE_WORKTREE = "orchestrator.git.worktrees.creation._ensure_worktree"


def _digest(*named: str) -> str:
    return hashlib.sha256("\0".join(named).encode()).hexdigest()


# Each launch as (the record the comment pins beside the command, the stage
# the resume names, and the digest its charge was reserved under): a fresh
# conversation at no recorded round or retry, and a pinned one resumed at a
# recorded round and retry.
_LAUNCHES = (
    ({}, None, _digest("developer", "implementing", "claude", _SPEC, "", "0", "")),
    (
        {"dev_session_id": _PINNED, "review_round": 2, "retry_count": 1},
        "fixing",
        _digest("developer", "fixing", "claude", _SPEC, _PINNED, "2", "1"),
    ),
)


class ReservedChargeTest(TestCase):
    """A charge reserved under a developer launch's identity, reused by the launch coming back."""

    def test_the_resume_reuses_the_reserved_charge(self) -> None:
        # The launch pays for no new run: its charge is only started, and the
        # reader names the fingerprint the charge was reserved under.
        for pinned, stage, digest in _LAUNCHES:
            with self.subTest(stage=stage):
                reused = (digest, 1, 1, ["started"])
                self.assertEqual(_resumed(pinned, stage, digest), reused)


def _resumed(pinned: dict, stage: str | None, digest: str) -> tuple:
    """Resume the issue `_seeded` seeds, as the resume naming `stage` does.

    What it leaves: the fingerprint the reader names for that resume before
    it launches, the processes it started, the runs the comment counts, and
    the phases the charge was audited in.
    """
    github, issue = _seeded(pinned, digest)
    state = github.read_pinned_state(issue)
    read = _developer_run._first_launch_fingerprint(state, stage or "implementing")
    runner = mock.MagicMock(return_value=_agent(session_id=_PINNED))
    with mock.patch(_RUNNER, runner), mock.patch(_ENSURE_WORKTREE, return_value=_FAKE_WT):
        _resume._resume_dev_with_text(_resume_request._DevResumeRequest(
            github, _TEST_SPEC, issue, state, "go on", stage=stage,
        ))
    return (
        read,
        runner.call_count,
        github.pinned_data(_ISSUE)["agent_runs_used"],
        _budget.phases(_budget.audited(github)),
    )


def _seeded(pinned: dict, digest: str) -> tuple[fakes.FakeGitHubClient, object]:
    """An implementing issue pinning `_SPEC` and `pinned`, one run charged and reserved under `digest`."""
    github = fakes.FakeGitHubClient()
    issue = fakes.make_issue(_ISSUE, label="workflow:implementing")
    github.add_issue(issue)
    github.seed_state(
        _ISSUE, dev_agent=_SPEC, agent_runs_used=1, agent_run_reservation="reserved", agent_run_fingerprint=digest,
        **pinned,
    )
    return github, issue


if __name__ == "__main__":
    main()
