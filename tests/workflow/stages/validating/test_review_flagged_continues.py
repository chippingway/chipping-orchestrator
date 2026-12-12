# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a continue answering a provider stop's park buys, and when it is spent.

A usage-limit park is answered as it always was: by any trusted continue its
batch has not read, words beside it held for the developer first.

A cyber-policy park's retry leaves the park standing on the pinned comment
until the return its reviewer comes back with is written, so a reviewer the
shutdown sweep kills, or one flagged again under a park edit that never lands,
would otherwise leave the same command buying the next reviewer too. The run
charge that starts the reviewer records the command as spent in the write its
process follows; a launch the run circuit turns away before that write spends
nothing, and the agent-run grant that lifts that park hands the command back.
So does a tick that holds the round the command bought for a later one: the
park is put back as it stood, for that later tick to answer again.

The park itself lands ahead of its notice, carrying the notice it owes, so a
first park whose notice never posted, or whose edit behind the notice is
refused, still stands, and no later poll spawns a reviewer over the flagged
subject: the next tick reads the notice back off the thread, or says it again
where the thread does not carry it, before any continue answers the park.
"""
from __future__ import annotations

import signal
import unittest
from functools import partial
from unittest.mock import MagicMock, patch

from orchestrator.workflow.engine import run_limit_dispatch as _run_limit_dispatch
from orchestrator.workflow.stages.validating import report_hold as _report_hold
from tests.workflow.stages.validating import (
    test_review_provider_stops as _stops,
    validating_review_test_support as review_support,
)

# A lifetime ledger the stopped reviewer spends the last run of, and the
# command that widens it.
_ALLOWANCE = 1
_MORE_RUNS = "/orchestrator add-agent-runs 1"

# The notice a cyber-policy park still owes its thread, and the comment under
# it where a trusted operator quotes it back before it was ever posted.
_NOTICE_OWED = "reviewer_cyber_policy_notice_owed"
_QUOTE_ID = _stops.CONTINUE_ID - 100

# The fake's comment post, the one a park's notice goes out through.
_POST = "comment"

# `(field, what it carries)`: the failed-run correlation a reviewer park's
# event can carry, of which a notice said again by a tick that holds no run
# carries the role alone.
_SAID_AGAIN = (
    ("agent_role", _stops.ROLE_REVIEWER),
    ("session_id", None),
    ("review_round", None),
    ("retry_count", None),
    ("pr_number", None),
)

# A continue carrying a requirement the developer report never saw.
_GUIDED_CONTINUE = f"New requirement: preserve the default for empty inputs.\n\n{_stops.BARE_CONTINUE}"

# `(continue, agents spawned)`: what a usage-limit park does with a continue
# written while its reviewer ran -- a bare one buys the reviewer, and one
# carrying words is requirements the developer answers first.
_LIMIT_ANSWERS = (
    (_stops.BARE_CONTINUE, [_stops.ROLE_REVIEWER, _stops.ROLE_REVIEWER]),
    (_GUIDED_CONTINUE, [_stops.ROLE_REVIEWER, "developer"]),
)

# The head every tick reads, the one the reviewer was handed.
_UNFIXED_HEADS = _stops.UNFIXED_HEAD * 8

# `(road, its hold)`: the two holds a round a continue bought can meet before
# its reviewer starts -- a pull request nobody could read as its subject was
# resolved, and a developer report still owed to the pull request.
_DEFERRALS = (
    ("unread pull request", lambda github: patch.object(github, "get_pr", side_effect=RuntimeError("unavailable"))),
    ("report owed", lambda _github: patch.object(_report_hold, "_report_holds_the_review", return_value=True)),
)


class _RefusesAfterTheNotice:
    """The fake's comment post, after which every edit of the pinned comment is refused.

    The only comment a flagged retry posts is its park's notice, so this is a
    park edit refused behind a notice that went out.
    """

    def __init__(self, github) -> None:
        self._github = github
        self._post = github.comment

    def __call__(self, owner, body):
        posted = self._post(owner, body)
        self._github.pinned_failures.refused.add(owner.number)
        return posted


class _LosesTheStartReceipt:
    """The fake's pinned write, its acknowledgment lost for the write recording the continue as spent.

    That write is the run charge's start, so this is a start write that
    landed unconfirmed.
    """

    def __init__(self, github) -> None:
        self._write = github.write_pinned_state

    def __call__(self, owner, state):
        saved = self._write(owner, state)
        if state.get(_stops.PARKED_ON) == _stops.CONTINUE_ID:
            raise RuntimeError("start write landed; acknowledgment lost")
        return saved


# `(road, its failure, (reviewers launched, notices on the thread))`: a start
# whose write landed, and what failed behind it. A park edit refused behind
# the second notice its reviewer took leaves that notice unrecorded; a start
# write whose acknowledgment was lost has the circuit invoke nothing at all.
_SPENT_BY_THE_START = (
    ("park edit refused behind the notice", lambda github: patch.object(
        github, _POST, side_effect=_RefusesAfterTheNotice(github),
    ), (1, 2)),
    ("start write landed unconfirmed", lambda github: patch.object(
        github, "write_pinned_state", side_effect=_LosesTheStartReceipt(github),
    ), (0, 1)),
)

# `(road, its failure)`: what can fail around a first park's notice -- the
# edit behind it, and a read of the thread's newest comment, which a park
# floored at its own notice never makes.
_AROUND_THE_NOTICE = (
    ("edit refused behind the notice", lambda github: patch.object(
        github, _POST, side_effect=_RefusesAfterTheNotice(github),
    )),
    ("thread unlisted", lambda github: patch.object(
        github, "latest_comment_id", side_effect=RuntimeError("unavailable"),
    )),
)


class _FlaggedTicks(_stops.CodexReviewTicks):
    """Ticks over an issue whose reviewer the cybersecurity filter stops."""

    def _flagged(self, body: str = _stops.BARE_CONTINUE, **seed) -> tuple:
        """An issue parked on a flagged reviewer, and a trusted continue reading `body` written under the park."""
        seeded = self._seeded(**seed)
        self._assert_parked(*seeded, _stops.FLAG_STOP)
        self._continues(seeded[1], _stops.CONTINUE_ID, body)
        return seeded

    def _retries(self, github, issue, run=None) -> MagicMock:
        """One tick whose reviewer, where one runs, is `run` -- by default flagged; the agent seam."""
        run_agent = _stops.stopped_cli(_stops.FLAG_STOP) if run is None else run
        return self._ticks(github, issue, run_agent=run_agent)[_stops.RUN_AGENT]


class LimitContinueTest(unittest.TestCase, _stops.CodexReviewTicks):
    """A usage-limit park takes the continue it always took, and hands its words to the developer first."""

    def test_limit_answers_a_continue_as_before(self) -> None:
        for body, spawned in _LIMIT_ANSWERS:
            with self.subTest(body=body):
                self.assertEqual(self._spawned_for(body), spawned)

    def _spawned_for(self, body: str) -> list:
        """The agents spawned once `body`, written while a reviewer ran into the limit, has been answered."""
        github, issue = self._seeded(last_action_comment_id=_stops.EARLY_CONTINUE_ID - 1)
        writes = partial(self._continues, issue, _stops.EARLY_CONTINUE_ID, body)
        self._ticks(github, issue, run_agent=_stops.stopped_cli(_stops.LIMIT_STOP, meanwhile=writes))
        parked = self._pinned(github, _stops.PARK_REASON, _stops.PARKED_ON)
        self.assertEqual(parked, (_stops.USAGE_LIMIT, None))
        approves = review_support._agent(last_message=review_support.REVIEW_APPROVED_MESSAGE)
        self._ticks(github, issue, run_agent=approves, head_shas=_UNFIXED_HEADS)
        if len(self._spawns(github)) < 2:
            self._ticks(github, issue, run_agent=approves, head_shas=_UNFIXED_HEADS)
        return self._spawns(github)

    def _spawns(self, github) -> list:
        return self._recorded(github, _stops.SPAWN_EVENT, _stops.ROLE_FIELD)


class FlaggedContinueSpendTest(unittest.TestCase, _FlaggedTicks):
    """One continue under a cyber-policy park starts one reviewer, whatever that reviewer's return leaves."""

    def test_an_interrupted_retry_spends_its_continue(self) -> None:
        github, issue = self._flagged()
        killed = review_support._agent(last_message="", interrupted=True, exit_code=-signal.SIGTERM)
        self._retries(github, issue, killed).assert_called_once()
        # The kill wrote nothing of the return, so the park still stands --
        # over a continue its start already spent.
        parked = self._pinned(github, _stops.PARK_REASON, _stops.PARKED_ON)
        self.assertEqual(parked, (_stops.CYBER_POLICY, _stops.CONTINUE_ID))
        self._assert_held(github, issue)
        self._continues(issue, _stops.LATER_CONTINUE_ID)
        self._retries(github, issue).assert_called_once()

    def test_a_landed_start_spends_its_continue(self) -> None:
        for road, fails, outcome in _SPENT_BY_THE_START:
            with self.subTest(road=road):
                github, issue = self._flagged()
                with fails(github):
                    self.assertEqual(self._retries(github, issue).call_count, outcome[0])
                self.assertEqual(len(github.posted_comments), outcome[1])
                github.pinned_failures.refused.clear()
                self.assertEqual(
                    self._pinned(github, _stops.PARK_REASON, _stops.PARKED_ON),
                    (_stops.CYBER_POLICY, _stops.CONTINUE_ID),
                )
                # The next tick reads back any notice the refused edit never
                # recorded, and answers nothing.
                self._retries(github, issue).assert_not_called()
                self._continues(issue, _stops.LATER_CONTINUE_ID)
                self._retries(github, issue).assert_called_once()

    def test_a_refused_launch_keeps_its_continue(self) -> None:
        github, issue = self._flagged(agent_run_allowance=_ALLOWANCE)
        self._retries(github, issue).assert_not_called()
        notice = issue.comments[0]
        self.assertEqual(self._pinned(github, _stops.PARKED_ON), (notice.id,))
        # The hold owes its sentence on the tick before the grant is read.
        self.assertTrue(self._held(github, issue))
        self._continues(issue, github.next_reply_id(issue), _MORE_RUNS)
        self.assertFalse(self._held(github, issue))
        self._retries(github, issue).assert_called_once()

    def _held(self, github, issue) -> bool:
        """Whether the spent-ledger hold keeps this tick off its handler."""
        return _run_limit_dispatch._run_limit_holds_the_tick(
            github, review_support._TEST_SPEC, issue, github.read_pinned_state(issue), False,
        )


class FlaggedParkStandsTest(unittest.TestCase, _FlaggedTicks):
    """A cyber-policy park stands from before its notice until a continue's reviewer has started."""

    def test_a_first_park_stands_behind_its_notice(self) -> None:
        for road, fails in _AROUND_THE_NOTICE:
            with self.subTest(road=road):
                github, issue = self._seeded()
                with fails(github):
                    self._retries(github, issue).assert_called_once()
                github.pinned_failures.refused.clear()
                self.assertEqual(self._pinned(github, _stops.PARK_REASON), (_stops.CYBER_POLICY,))
                # The quiet tick after it spawns nothing and says nothing again.
                self._retries(github, issue).assert_not_called()
                self.assertEqual(len(github.posted_comments), 1)
                self._continues(issue, _stops.CONTINUE_ID)
                self._retries(github, issue).assert_called_once()

    def test_an_unposted_notice_is_said_once(self) -> None:
        github, issue = self._seeded()
        self._rejects_the_notice(github, issue)
        # Said on the next tick under an edit refused behind it, then read back
        # off the thread rather than said twice.
        with patch.object(github, _POST, side_effect=_RefusesAfterTheNotice(github)):
            self._retries(github, issue).assert_not_called()
        github.pinned_failures.refused.clear()
        self._retries(github, issue).assert_not_called()
        self.assertEqual(len(github.posted_comments), 1)
        # Said by a tick that held no run, its park event names the reviewer's
        # role and nothing else of a run.
        for field, carried in _SAID_AGAIN:
            self.assertEqual(self._recorded(github, _stops.PARK_EVENT, field), [carried], field)
        notice = issue.comments[-1]
        self.assertEqual(self._pinned(github, _stops.PARKED_ON), (notice.id,))
        self._continues(issue, _stops.CONTINUE_ID)
        self._retries(github, issue).assert_called_once()

    def test_a_held_round_keeps_its_continue(self) -> None:
        for road, holds in _DEFERRALS:
            with self.subTest(road=road):
                github, issue = self._flagged()
                parked = self._pinned(github, _stops.PARK_REASON, _stops.PARKED_ON, _stops.AGENT_RUNS_USED)
                with holds(github):
                    self._retries(github, issue).assert_not_called()
                self.assertEqual(
                    self._pinned(github, _stops.PARK_REASON, _stops.PARKED_ON, _stops.AGENT_RUNS_USED), parked,
                )
                self._assert_one_start(github, issue)

    def _rejects_the_notice(self, github, issue) -> None:
        """A flagged reviewer whose park's notice GitHub rejected, and a trusted operator quoting that notice."""
        with patch.object(github, _POST, side_effect=RuntimeError("rejected")), self.assertRaises(RuntimeError):
            self._retries(github, issue)
        self.assertEqual(self._pinned(github, _stops.PARK_REASON), (_stops.CYBER_POLICY,))
        # Words that are not ours are no notice, whoever quotes them.
        owed = self._pinned(github, _NOTICE_OWED)[0]
        self._continues(issue, _QUOTE_ID, body=f"> {owed}")

    def _assert_one_start(self, github, issue) -> None:
        """The continue the hold kept starts one reviewer, and its interrupted run spends it."""
        killed = review_support._agent(last_message="", interrupted=True, exit_code=-signal.SIGTERM)
        self._retries(github, issue, killed).assert_called_once()
        self._retries(github, issue).assert_not_called()
        self.assertEqual(self._pinned(github, _stops.PARKED_ON), (_stops.CONTINUE_ID,))


if __name__ == "__main__":
    unittest.main()
