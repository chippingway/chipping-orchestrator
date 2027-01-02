# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Shared fixtures and protocol values for implementing retry tests."""

from __future__ import annotations

from types import MappingProxyType
from unittest import mock

from orchestrator import config
from orchestrator.github.labels import BACKLOG_LABEL, PAUSED_LABEL
from orchestrator.workflow.engine import retry_budget as _retry_budget
from orchestrator.workflow.stages.implementing import retry_cap as _implementing_retry_cap
from tests.support import fakes
from tests.workflow import fixtures
from tests.workflow.dev_session import session_test_support as _session_support
from tests.workflow.stages import implementing_fixing_test_cases

patch = mock.patch

FakeComment = fakes.FakeComment
FakeGitHubClient = fakes.FakeGitHubClient
FakeLabel = fakes.FakeLabel
FakePR = fakes.FakePR
FakeUser = fakes.FakeUser
make_issue = fakes.make_issue
IssueScenario = implementing_fixing_test_cases.IssueScenario

BACKEND_CLAUDE = fixtures.BACKEND_CLAUDE
BACKEND_CODEX = fixtures.BACKEND_CODEX
LABEL_DONE = fixtures.LABEL_DONE
LABEL_IMPLEMENTING = fixtures.LABEL_IMPLEMENTING
LABEL_VALIDATING = fixtures.LABEL_VALIDATING
REVIEW_APPROVED_MESSAGE = fixtures.REVIEW_APPROVED_MESSAGE
_PatchedWorkflowMixin = fixtures._PatchedWorkflowMixin
_TEST_SPEC = fixtures._TEST_SPEC
_agent = fixtures._agent
_reported = fixtures._reported
_issue_branch = fixtures._issue_branch
_open_pr_for = fixtures._open_pr_for
_iso_hours_ago = fixtures._iso_hours_ago

KEY_AWAITING_HUMAN = _session_support.KEY_AWAITING_HUMAN
KEY_DEV_AGENT = _session_support.KEY_DEV_AGENT
KEY_DEV_SESSION_ID = _session_support.KEY_DEV_SESSION_ID
KEY_LAST_ACTION_COMMENT_ID = _session_support.KEY_LAST_ACTION_COMMENT_ID
KEY_PARK_REASON = "park_reason"
KEY_RETRY_CAP_CONTINUED = "retry_cap_continued"
KEY_RETRY_CAP_NOTICE = "retry_cap_notice"
KEY_RETRY_CAP_STAGE = "retry_cap_stage"
KEY_RETRY_COUNT = "retry_count"

COMMENTS_AFTER = "comments_after"
RUN_AGENT = _session_support.RUN_AGENT

# The park handler the stage answers a spent budget with.
retry_cap = _implementing_retry_cap
RESUME_SESSION_ID = _session_support.RESUME_SESSION_ID

POISONED_SESSION = _session_support.POISONED_SESSION
FRESH_SESSION = _session_support.FRESH_SESSION
UNREAD_SESSION = "sess-unread"

RESUME_PROMPT_FRAGMENT = _session_support.RESUME_PROMPT_FRAGMENT
STALE_SESSION_STDERR = _session_support.STALE_SESSION_STDERR
DEFAULT_SESSION = _session_support.DEFAULT_SESSION
DEV_SESSION = _session_support.DEV_SESSION
DONE_MESSAGE = _session_support.DONE_MESSAGE
OK_MESSAGE = _session_support.OK_MESSAGE

FRESH_BACKEND_ISSUE = 20
REVIEW_BACKEND_ISSUE = 21
DEV_FIX_BACKEND_ISSUE = 22
UNREAD_SESSION_ISSUE = 23
HUMAN_REPLY_ID = 1100
ACTION_COMMENT_ID = 900
EXPIRED_WINDOW_HOURS = 25
RETRY_CAP_PARK_ISSUE = 10
RETRY_CAP_TICKS = 3

# The audit phases one retry-cap park reports, in the spellings a record
# carries them under.
RETRY_CAP_EVENT = "retry_cap"
PHASE_CONTINUED = "continued"
PHASE_DELIVERED = "delivered"
PHASE_RECONCILED = "reconciled"
PHASE_STANDING = "standing"

PARK_RETRY_CAP = "retry_cap"
STAGE_IMPLEMENTING = "implementing"
CONTINUE_COMMAND = _session_support.CONTINUE_COMMAND
GUIDANCE_REPLY = _session_support.GUIDANCE_REPLY
TRUSTED_AUTHOR = _session_support.TRUSTED_AUTHOR
OUTSIDE_AUTHOR = "stranger"
ALLOWED_AUTHORS = "ALLOWED_ISSUE_AUTHORS"
# The two replies these scenarios are written out of: the operator's command,
# and words that are not one.
TRUSTED_COMMAND = (CONTINUE_COMMAND, TRUSTED_AUTHOR)
TRUSTED_GUIDANCE = (GUIDANCE_REPLY, TRUSTED_AUTHOR)
RETRY_CAP_CONTINUE_ISSUE = 11
# The two control labels that park an issue outside the state machine, so none
# of this stage's handlers runs while one of them is on.
HARD_SKIP_LABELS = (BACKLOG_LABEL, PAUSED_LABEL)
CONTINUE_PR_NUMBER = _session_support.CONTINUE_PR_NUMBER
PARKED_WATERMARK = _session_support.PARKED_WATERMARK
FIRST_REPLY_ID = _session_support.FIRST_REPLY_ID
GRANTED_ATTEMPTS = 1
# The sentence a park took and an unreadable thread left unsaid.
OWED_NOTICE = "hit retry cap (3/day) for implementing; manual intervention"
STALE_CONTENT_HASH = "stale-hash"
STUCK_MESSAGE = "still stuck"
# What the fake reports for a pull request a human already merged.
PR_CLOSED = "closed"
DRIFT_RESUME_NOTICE = "issue body changed; resuming dev session"

# Records this park may not spend: the commit an approval still owes a push
# for, the pull request the work already has, and a live generation.
UNTOUCHED_RECORDS = MappingProxyType({
    "pr_number": CONTINUE_PR_NUMBER,
    "late_approved_sha": "candidate-sha",
    "late_cycle_id": 3,
    "late_generation": 2,
    "late_phase": "measuring",
})


class _RetryCapFixtureMixin(_PatchedWorkflowMixin):
    def _seeded(self, **state):
        gh = FakeGitHubClient()
        issue = make_issue(8, label=LABEL_IMPLEMENTING)
        gh.add_issue(issue)
        if state:
            gh.seed_state(8, **state)
        return gh, issue


class _RetryCapParkMixin(_PatchedWorkflowMixin):
    """One issue whose budget is spent, and the ticks that refuse it."""

    def _exhausted(self):
        gh = FakeGitHubClient()
        issue = fakes.make_issue(
            RETRY_CAP_PARK_ISSUE, label=LABEL_IMPLEMENTING,
        )
        gh.add_issue(issue)
        gh.seed_state(
            RETRY_CAP_PARK_ISSUE,
            retry_count=RETRY_CAP_TICKS,
            retry_window_start=_iso_hours_ago(1),
        )
        return gh, issue

    def _refuse(
        self, gh, issue, *, persist: bool = True, cap: int = RETRY_CAP_TICKS,
    ) -> bool:
        """One tick's gate, read from and written back to durable state."""
        state = gh.read_pinned_state(issue)
        with patch.object(config, "MAX_RETRIES_PER_DAY", cap):
            allowed = _retry_budget._charge_or_park(
                gh, issue, state, stage=STAGE_IMPLEMENTING,
            )
        if persist:
            gh.write_pinned_state(issue, state)
        return allowed

    def _phases(self, gh) -> list:
        """The audit trail this park has left, in the order it left it."""
        return [
            record["phase"]
            for record in gh.recorded_events
            if record["event"] == RETRY_CAP_EVENT
        ]


class _RetryCapContinueMixin(_RetryCapParkMixin):
    """The same park one tick on: the replies a human writes on it.

    The park is seeded rather than reached through the gate, because what
    these cover is every tick AFTER the one that took it -- which is all of
    them until somebody answers -- and they read the same audit trail.
    """

    def _parked(self, *replies, window_hours: int = 1, **records):
        gh = FakeGitHubClient()
        issue = make_issue(RETRY_CAP_CONTINUE_ISSUE, label=LABEL_IMPLEMENTING)
        issue.comments.extend(
            FakeComment(
                id=FIRST_REPLY_ID + offset, body=body, user=FakeUser(author),
            )
            for offset, (body, author) in enumerate(replies)
        )
        gh.add_issue(issue)
        gh.add_pr(FakePR(
            number=CONTINUE_PR_NUMBER,
            head_branch=_issue_branch(RETRY_CAP_CONTINUE_ISSUE),
        ))
        gh.seed_state(RETRY_CAP_CONTINUE_ISSUE, **{
            "awaiting_human": True,
            "park_reason": PARK_RETRY_CAP,
            "retry_cap_stage": STAGE_IMPLEMENTING,
            "retry_count": RETRY_CAP_TICKS,
            "retry_window_start": _iso_hours_ago(window_hours),
            "last_action_comment_id": PARKED_WATERMARK,
        } | records)
        return gh, issue

    def _granted(self, **records):
        """The same issue after a restart, with the grant already durable.

        What a continuation left behind and nothing has spent: no park, one
        attempt owed, and a window opened at the grant.
        """
        return self._parked(
            awaiting_human=False,
            park_reason=None,
            retry_cap_stage=None,
            retry_cap_continued=GRANTED_ATTEMPTS,
            retry_count=0,
            **records,
        )

    def _pinned(self, gh) -> dict:
        return gh.pinned_data(RETRY_CAP_CONTINUE_ISSUE)

    def _only_trusted(self):
        """Narrow the allowlist, so an outsider's copy of a command is one."""
        return patch.object(config, ALLOWED_AUTHORS, (TRUSTED_AUTHOR,))

    def _decide(self, gh, issue) -> bool:
        """Whether one tick's answer to the park is that it still stands."""
        state = gh.read_pinned_state(issue)
        with self._only_trusted():
            return retry_cap._park_owns_the_tick(gh, issue, state)

    def _assert_fresh_run(self, mocks):
        """The one call this tick made, proved not to be a resume.

        A resume is the failure every grant-funded road is watched for: it
        runs an agent without passing the gate, so the counter it never
        touched and the grant it never spent would let the issue run again
        for free.
        """
        spawn = mocks[RUN_AGENT]
        spawn.assert_called_once()
        self.assertIsNone(spawn.call_args.kwargs["options"].resume_session_id)
        return spawn
