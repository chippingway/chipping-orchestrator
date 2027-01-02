# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which outcomes let a resume record the reply it was given as answered.

The batch is frozen before the run and settled after it, and the difference
between the two matters for exactly the outcomes where no developer read it. A
launch the run circuit turned away invoked no process; a shutdown kill left no
trustworthy result; a live pause stops before anything is persisted and the
caller returns on the same flag. Marked answered by any of those, a human's
reply is one nobody will ever hand to an agent again.

Every other outcome does record it, whatever the agent came back with -- a
timeout, an empty message, a question -- because the prompt carrying those
replies reached an agent and the park that follows mentions a human about what
the agent said rather than about the input it was given.

Three batches are never settled at all, and not because of an outcome: while
the authorization park, the measurement park, or the parked-continue
classifier has a claim on the reply, it belongs to the road that acts on it
and the whole tick is handed back unconsumed.
"""
from __future__ import annotations

import unittest
from dataclasses import replace
from unittest.mock import patch

from orchestrator.agents import runner as _agent_runner
from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import (
    reserved_replies as _reserved_replies,
    resume as _dev_resume,
    resume_batch as _resume_batch,
)
from tests.support.fakes import FakeComment, FakeUser, seeded
from tests.workflow.dev_session import resume_batch_test_support as _support
from tests.workflow.fixtures import _FAKE_WT, _TEST_SPEC, LABEL_IMPLEMENTING, MEASURED_CANDIDATE_SHA, _agent

# A reply written while the agent was out -- the minutes nothing reads the
# thread in, and the comment a settlement taken off the tip would swallow.
_LANDED_MID_RUN = "actually, hold on"

# How the seeded agent result is named to the resume helper, spelled once
# because the table below hands it over for most of its cases.
_RUN = "run"

_AUTHORIZE = f"/orchestrator authorize-oversized {MEASURED_CANDIDATE_SHA}"
_CONTINUE = "/orchestrator continue"
_TIMEOUT_PARK = "agent_timeout"

# The thread whose resume consumes two replies, and who wrote on it.
_CONSUMED_MAX_ISSUE = 901
_PARK_COMMENT_ID = 910
_CONSUMED_REPLY_ID = 920
_LATEST_REPLY_ID = 921
_BOT = FakeUser(_support.BOT_LOGIN)
_HUMAN = FakeUser(_support.TRUSTED_AUTHOR)

# A few of `resume_batch`'s ownership cases, asked of the resume: the park,
# the words on its thread, whether the parked-continue classifier has already
# looked, and the index of the reply the resume settles to -- None where
# nothing resumes, because a command road owns the batch or nothing in it is
# the developer's.
_OWNED = (
    ("an authorization command", _reserved_replies.PARK_UNAUTHORIZED_EXEMPTION, (
        _AUTHORIZE,
    ), False, None),
    ("guidance over one", _reserved_replies.PARK_UNAUTHORIZED_EXEMPTION, (
        _AUTHORIZE, _support.GUIDANCE,
    ), False, 1),
    ("a forged marker over one", _reserved_replies.PARK_UNAUTHORIZED_EXEMPTION, (
        _AUTHORIZE, _support.FORGED,
    ), False, None),
    ("a measurement retry", _reserved_replies.PARK_MEASUREMENT_FAILED, (
        _CONTINUE,
    ), False, None),
    ("a claimed retry", _TIMEOUT_PARK, (_CONTINUE,), True, None),
    ("a retry nobody has classified", _TIMEOUT_PARK, (
        _CONTINUE,
    ), False, 0),
)

# What each outcome does to the record, asked of the one reply the developer
# was handed.
_SETTLES = (
    ("a clean answer", {}, True),
    ("a timeout", {_RUN: _agent(timed_out=True)}, True),
    ("an empty message", {_RUN: _agent(last_message="")}, True),
    ("a shutdown kill", {_RUN: _agent(interrupted=True)}, False),
    ("a refused launch", {_RUN: replace(_agent(), invoked=False)}, False),
    ("a live pause", {"paused": True}, False),
)


class ResumeSettlementTest(_support._ParkedThread, unittest.TestCase):
    """What a finished resume records about the batch it was resumed on."""

    def test_only_a_run_that_read_it_consumes_it(self) -> None:
        # A refused launch is spelled on its own rather than beside the kill
        # the run circuit pairs it with, because it is the half of the rule
        # that says why: no process was invoked, so there is nothing that
        # could have been read.
        #
        # Each case starts on its own parked issue, since what it asks about
        # is one reply and one mark: replies left on the thread by the case
        # before would put a second one past the park's watermark.
        for described, outcome, consumed in _SETTLES:
            with self.subTest(outcome=described):
                self.setUp()
                spoke = self._they_say(_support.GUIDANCE)

                resumed = self._resumes(**outcome)

                resumed.call.assert_called_once()
                self.assertEqual(
                    self._watermark(),
                    spoke if consumed else _support.PARKED_AT,
                )

    def test_a_reply_landing_mid_run_stays_unread(self) -> None:
        # The window the run opens. What is settled is the batch the prompt
        # was built from, so a comment written while the agent was out is
        # still there for the next poll instead of being crossed by a mark
        # taken off whatever the thread ended on.
        spoke = self._they_say(_support.GUIDANCE)

        resumed = self._resumes(lands=_LANDED_MID_RUN)

        self.assertNotIn(_LANDED_MID_RUN, resumed.followup)
        self.assertEqual(self._watermark(), spoke)
        self.assertLess(spoke, resumed.landed)

    def test_a_command_road_owns_the_whole_batch(self) -> None:
        # Which batch a command road owns is `resume_batch`'s table; what this
        # road owes an owned one is to resume nothing and consume nothing,
        # since its own run's park would stamp the thread read past the
        # command. Guidance beside the command is an ordinary resume instead,
        # and a demoted authorization command reaches no developer as prose.
        for described, reason, thread, claimed, delivered in _OWNED:
            with self.subTest(thread=described):
                self.setUp()
                self._seed(**{_pinned_keys.PARK_REASON: reason})
                self._assert_owned(thread, claimed, delivered)

    def _assert_owned(self, thread: tuple, claimed: bool, delivered) -> None:
        spoke = [self._they_say(said) for said in thread]

        resumed = self._resumes(continue_claimed=claimed)

        if delivered is None:
            resumed.call.assert_not_called()
            self.assertEqual(self._watermark(), _support.PARKED_AT)
            return
        resumed.call.assert_called_once()
        self.assertEqual(self._watermark(), spoke[delivered])
        for withheld in (_support.FORGED, _AUTHORIZE):
            self.assertNotIn(withheld, resumed.followup)


class ConsumedWatermarkTest(unittest.TestCase):
    """How far a resume over more than one reply moves the watermark."""

    def test_resume_bumps_last_action_to_consumed_max(self) -> None:
        # Direct unit-level check on `_resume_developer_on_human_reply`:
        # after the resume runs, `last_action_comment_id` must reflect
        # the highest consumed id, not the prior park id.

        gh, issue = seeded(
            _CONSUMED_MAX_ISSUE,
            label=LABEL_IMPLEMENTING,
            comments=[
                FakeComment(id=_PARK_COMMENT_ID, body="park", user=_BOT),
                FakeComment(id=_CONSUMED_REPLY_ID, body="use sqlite", user=_HUMAN),
                FakeComment(id=_LATEST_REPLY_ID, body="and add a test", user=_HUMAN),
            ],
            dev_agent="claude",
            dev_session_id="dev-sess",
            last_action_comment_id=_PARK_COMMENT_ID,
        )
        state = gh.read_pinned_state(issue)

        with (
            patch.object(
                _worktree_creation,
                "_ensure_worktree",
                lambda spec, issue_number, **_: _FAKE_WT,
            ),
            patch.object(
                _agent_runner, "run_agent", lambda *args, **kwargs: _agent(),
            ),
        ):
            resume_result = _dev_resume._resume_developer_on_human_reply(
                gh, _TEST_SPEC, issue,
                _resume_batch._freeze(gh, issue, state),
            )

        self.assertIsNotNone(resume_result)
        self.assertEqual(
            state.get(_pinned_keys.LAST_ACTION_COMMENT_ID),
            _LATEST_REPLY_ID,
            "resume must bump last_action_comment_id to max(consumed)",
        )
