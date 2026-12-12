# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A Codex reviewer its provider stopped -- on the usage limit or the cybersecurity filter -- and what answers it."""

from __future__ import annotations

import copy
import signal
import unittest
from operator import itemgetter
from typing import NamedTuple
from unittest.mock import MagicMock, patch

from orchestrator import config
from orchestrator.agents import processes as _agent_processes, runner as _agent_runner
from orchestrator.workflow.engine import prompt_context as _prompt_context
from tests.agents import agent_test_support as _agent_support, codex_stream_cases as _streams
from tests.workflow.stages.validating import validating_review_test_support as review_support

ISSUE = review_support.FRESH_REVIEW_ISSUE
PR = review_support.FRESH_REVIEW_PR
CONTINUE_ID = 1400
# A continue written after the park notices the ticks under test post.
LATER_CONTINUE_ID = 1500
# A continue the thread carries below a park's notice, as one written while
# the stopped reviewer ran is.
EARLY_CONTINUE_ID = 1300
TRUSTED_LOGIN = "geserdugarov"
CODEX = "codex"
RUN_AGENT = review_support.RUN_AGENT
ROLE_REVIEWER = review_support.ROLE_REVIEWER
AWAITING_HUMAN = review_support.AWAITING_HUMAN
REVIEW_ROUND = review_support.REVIEW_ROUND
PR_NUMBER = review_support.PR_NUMBER
PARK_REASON = "park_reason"
AGENT_RUNS_USED = "agent_runs_used"
EVENT_NAME = "event"
PARK_EVENT = "park_awaiting_human"
REASON_FIELD = "reason"
SPAWN_EVENT = "agent_spawn"
ROLE_FIELD = "agent_role"
USAGE_LIMIT = "reviewer_usage_limit"
CYBER_POLICY = "reviewer_cyber_policy"
TIMEOUT = "reviewer_timeout"
# The newest comment a continue answering a cyber-policy park has to postdate:
# the park's notice, or the continue whose reviewer already started.
PARKED_ON = "reviewer_cyber_policy_floor_comment_id"
BARE_CONTINUE = "/orchestrator continue"
# A continue that asks, in words beside the command, for what it buys anyway.
WORDED_ASK = "Please retry the same review."
WORDED_CONTINUE = f"{WORDED_ASK}\n\n{BARE_CONTINUE}"
# A continue no longer than its command, padded past what a round's prompt
# quotes of the thread, so the round that reads it cannot mark it read.
_PAST_THE_EXCERPT = " " * (_prompt_context._EXCERPT_CHARS + 100)
CUT_SHORT_CONTINUE = f"/orchestrator{_PAST_THE_EXCERPT}continue"
# What a provider-stop park leaves as it found it: the round it did not spend,
# the pull request and branch, the developer's session, and the returned
# verdict and verification evidence it changed none of.
KEPT_FIELDS = (
    REVIEW_ROUND,
    PR_NUMBER,
    "branch",
    "dev_session_id",
    "review_returned_verdict",
    "verification_evidence_current",
    "verification_evidence_pending",
)
LIMIT_HEADLINE = "Codex usage limit"
FLAG_HEADLINE = "Codex's cybersecurity filter"
RETRY_PROMISE = "trusted `/orchestrator continue` retries the reviewer"
# The head an approval is returned on: the one the reviewer was handed.
UNFIXED_HEAD = (review_support.BEFORE_FIX_SHA,)
# The session the captured usage-limit stream's `thread.started` names.
CAPTURED_SESSION = "01a12719-eef4-7330-b188-a4ccd5feef66"

# What no provider-stop notice says, since nobody has a missing verdict to
# adjudicate.
NOTICE_OMITS = ("did not emit a VERDICT line", "manual adjudication")

# The warning a flagged run is logged with: the code its stream carried --
# none, printed as the message alone -- and the provider's words.
FLAG_LOGGED = (
    "reviewer stopped by Codex's cybersecurity filter; code=None "
    f"message={_streams.ROLLOUT_CYBER_POLICY_MESSAGE!r}"
)

# A park event's reason and the correlation it carries.
_PARK_CORRELATION = itemgetter(REASON_FIELD, "agent_role", "session_id", REVIEW_ROUND, PR_NUMBER)


class _Stop(NamedTuple):
    """A provider stop: the stream the CLI printed, the park it earns, and what its notice says."""

    stdout: str
    reason: str
    session: str
    says: tuple[str, ...]


LIMIT_STOP = _Stop(
    _streams.CAPTURED_LIMIT_STDOUT,
    USAGE_LIMIT,
    CAPTURED_SESSION,
    (LIMIT_HEADLINE, _streams.CAPTURED_RESET, RETRY_PROMISE, f"> {_streams.CAPTURED_LIMIT_MESSAGE}"),
)
FLAG_STOP = _Stop(
    _streams.FLAGGED_STDOUT,
    CYBER_POLICY,
    _streams.FLAGGED_SESSION,
    (
        FLAG_HEADLINE,
        RETRY_PROMISE,
        "No verdict or verification evidence is changed.",
        f"> {_streams.ROLLOUT_CYBER_POLICY_MESSAGE}",
    ),
)

# Reviews that completed and wrote about a stop rather than ran into one.
LIMIT_MENTION = f"The retry path now reports this provider refusal: {_streams.ROLLOUT_LIMIT_MESSAGE}"
FLAG_MENTION = f"The provider refused an earlier run: {_streams.ROLLOUT_CYBER_POLICY_MESSAGE}"
_MENTION_EVENTS = (_streams.turn_started(), _streams.agent_message(LIMIT_MENTION), _streams.turn_completed())
COMPLETED_MENTION_STDOUT = _streams.codex_jsonl(*_MENTION_EVENTS)
_FLAG_MENTION_EVENTS = (_streams.turn_started(), _streams.agent_message(FLAG_MENTION), _streams.turn_completed())
_DISCONNECTED = _streams.turn_failed("stream disconnected before completion")
DISCONNECTED_STDOUT = _streams.codex_jsonl(_streams.turn_started(), _DISCONNECTED)

# `(run, park event reason, park_reason kept)`: a review that completed and
# only quoted a stop is the reviewer's text for a human, a Codex turn that
# failed on anything else is a crash the next tick retries, and a timeout is a
# timeout whatever its stream ended on.
NOT_PROVIDER_STOPS = (
    (
        review_support._agent(last_message=LIMIT_MENTION, stdout=COMPLETED_MENTION_STDOUT, exit_code=0),
        "reviewer_no_verdict",
        None,
    ),
    (
        review_support._agent(
            last_message=FLAG_MENTION, stdout=_streams.codex_jsonl(*_FLAG_MENTION_EVENTS), exit_code=0,
        ),
        "reviewer_no_verdict",
        None,
    ),
    (
        review_support._agent(last_message="", stdout=DISCONNECTED_STDOUT, exit_code=1),
        "reviewer_failed",
        "reviewer_failed",
    ),
    (
        review_support._agent(timed_out=True, stdout=_streams.CAPTURED_LIMIT_STDOUT),
        TIMEOUT,
        TIMEOUT,
    ),
    (
        review_support._agent(timed_out=True, stdout=_streams.FLAGGED_STDOUT),
        TIMEOUT,
        TIMEOUT,
    ),
)

# The dispatch the agent seam stands in for, read before any test patches it.
_DISPATCH = _agent_runner.run_agent


class _CodexCli:
    """The real Codex backend, run over a CLI that printed `stdout` and exited `returncode`.

    The stand-in CLI writes nothing to the `-o` file the backend reads its
    final message from, as a turn its provider stopped leaves it, so the
    result is the backend's own: an empty message beside that stream.
    `meanwhile` is what somebody else does while the run is out.
    """

    def __init__(self, stdout: str, returncode: int, meanwhile=None) -> None:
        self._stdout = stdout
        self._returncode = returncode
        self._meanwhile = meanwhile

    def __call__(self, backend, prompt, cwd, **options):
        if self._meanwhile is not None:
            self._meanwhile()
        exited = _agent_support.completed(stdout=self._stdout, returncode=self._returncode)
        with patch.object(_agent_processes.subprocess, "Popen", return_value=exited):
            return _DISPATCH(backend, prompt, cwd, **options)


def _events(github, name: str) -> list[dict]:
    """The `name` events the ticks so far recorded, in order."""
    return [event for event in github.recorded_events if event[EVENT_NAME] == name]


class CodexReviewTicks(review_support.FreshReviewFixtureMixin):
    def _ticks(self, github, issue, **run_options):
        """One validating tick under a Codex reviewer, the author allowlist on.

        A reviewer run the case names nothing else for is the captured Codex
        CLI stopping on the limit.
        """
        run_options.setdefault(RUN_AGENT, stopped_cli(LIMIT_STOP))
        with (
            patch.object(config, "REVIEW_AGENT", CODEX),
            patch.object(config, "ALLOWED_ISSUE_AUTHORS", (TRUSTED_LOGIN,)),
        ):
            return self._run_validating(github, issue, **run_options)

    def _continues(self, issue, comment_id: int, body: str = BARE_CONTINUE):
        """A trusted operator's `body` written under the park as comment `comment_id`; that comment."""
        written = review_support.FakeComment(id=comment_id, body=body, user=review_support.FakeUser(TRUSTED_LOGIN))
        issue.comments.append(written)
        return written

    def _pinned(self, github, *fields: str) -> tuple:
        """The issue's pinned `fields`, in order."""
        pinned = github.pinned_data(ISSUE)
        return tuple(pinned.get(field) for field in fields)

    def _recorded(self, github, name: str, field: str) -> list:
        """The `field` of every `name` event the ticks so far recorded, in order."""
        return [event.get(field) for event in _events(github, name)]

    def _assert_parked(self, github, issue, stop: _Stop) -> None:
        """One tick whose reviewer `stop` names: one launch, its park, and everything else kept."""
        kept = self._pinned(github, *KEPT_FIELDS)
        mocks = self._ticks(github, issue, run_agent=stopped_cli(stop))
        mocks[RUN_AGENT].assert_called_once()
        mocks["_cleanup_terminal_branch"].assert_not_called()
        parked = self._pinned(github, AWAITING_HUMAN, PARK_REASON, AGENT_RUNS_USED)
        self.assertEqual(parked, (True, stop.reason, 1))
        self.assertEqual(self._pinned(github, *KEPT_FIELDS), kept)
        self.assertEqual(github.pulls[PR].state, "open")
        self.assertEqual(github.label_history, [])
        # The notice is the thread's newest comment, and what a continue
        # answering a cyber-policy park has to postdate; a usage-limit park
        # records no such floor.
        floor = issue.comments[-1].id if stop.reason == CYBER_POLICY else None
        self.assertEqual(self._pinned(github, PARKED_ON), (floor,))
        self._assert_notice(github, stop)

    def _assert_notice(self, github, stop: _Stop) -> None:
        """The park's one notice, its event's reason and correlation, and no verdict reported."""
        self.assertEqual(len(github.posted_comments), 1)
        notice = github.posted_comments[0][1]
        for said in stop.says:
            self.assertIn(said, notice)
        for omitted in NOTICE_OMITS:
            self.assertNotIn(omitted, notice)
        self.assertEqual(
            [_PARK_CORRELATION(event) for event in _events(github, PARK_EVENT)],
            [(stop.reason, ROLE_REVIEWER, stop.session, 0, PR)],
        )
        self.assertEqual(_events(github, "review_verdict"), [])

    def _assert_held(self, github, issue) -> None:
        """A poll over the park, which runs, announces, posts, and writes nothing."""
        parked = copy.deepcopy(github.pinned_data(ISSUE))
        footprint = (github.write_state_calls, len(github.posted_comments))
        self._ticks(github, issue)[RUN_AGENT].assert_not_called()
        self.assertEqual(github.pinned_data(ISSUE), parked)
        self.assertEqual((github.write_state_calls, len(github.posted_comments)), footprint)


def stopped_cli(stop: _Stop, meanwhile=None) -> MagicMock:
    """An agent seam whose every run is the Codex CLI printing `stop`'s stream and exiting 1, `meanwhile` done."""
    return MagicMock(side_effect=_CodexCli(stop.stdout, returncode=1, meanwhile=meanwhile))


class ProviderStopJourneyTest(unittest.TestCase, CodexReviewTicks):
    """A Codex reviewer its provider stopped parks until a trusted continue buys a fresh one."""

    def test_limit_parks_until_a_trusted_continue(self) -> None:
        github, issue = self._seeded()
        self._assert_parked(github, issue, LIMIT_STOP)
        # Another poll is no evidence the quota reset.
        self._assert_held(github, issue)
        self._assert_bought_reviewer(github, issue, LIMIT_STOP)
        # The bought reviewer read the command, so it buys nothing again.
        self._assert_held(github, issue)

    def test_flag_parks_until_a_trusted_continue(self) -> None:
        # A continue the thread carries below the park's notice -- written
        # while the stopped reviewer ran -- is above the mark the park leaves,
        # and answers a notice nobody had read yet.
        github, issue = self._seeded(last_action_comment_id=EARLY_CONTINUE_ID - 1)
        self._continues(issue, EARLY_CONTINUE_ID)
        with self.assertLogs("orchestrator.workflow", "WARNING") as logged:
            self._assert_parked(github, issue, FLAG_STOP)
            flag_lines = [line for line in logged.output if FLAG_LOGGED in line]
        self.assertEqual(len(flag_lines), 1)
        # Another poll would hand a fresh reviewer the very subject that was
        # flagged, so it spawns, posts, and writes nothing.
        self._assert_held(github, issue)
        self._assert_bought_reviewer(github, issue, FLAG_STOP)
        self._assert_held(github, issue)

    def test_one_continue_buys_one_reviewer(self) -> None:
        # The round a continue buys marks the thread read only as far as its
        # prompt quoted it. A command it cut short stays unread, and is no
        # second reviewer once the first is flagged again; a newer one is, and
        # deleting that one leaves the park no command it has not answered.
        github, issue = self._seeded()
        self._assert_parked(github, issue, FLAG_STOP)
        for comment_id in (CONTINUE_ID, LATER_CONTINUE_ID):
            written = self._continues(issue, comment_id, CUT_SHORT_CONTINUE)
            self._ticks(github, issue, run_agent=stopped_cli(FLAG_STOP))[RUN_AGENT].assert_called_once()
            self.assertEqual(self._pinned(github, PARK_REASON), (CYBER_POLICY,))
            self.assertGreater(github.pinned_data(ISSUE)[PARKED_ON], comment_id)
            self._assert_held(github, issue)
        self.assertIsNone(github.pinned_data(ISSUE).get("last_action_comment_id"))
        issue.comments.remove(written)
        self._assert_held(github, issue)

    def test_words_beside_a_continue_buy_a_reviewer(self) -> None:
        # Under the cybersecurity filter's park, words beside the command are
        # no requirements the developer owes an answer first: the bought
        # reviewer is handed them with the thread, and its approval stands.
        github, issue = self._seeded()
        self._assert_parked(github, issue, FLAG_STOP)
        self._continues(issue, CONTINUE_ID, WORDED_CONTINUE)
        approval = review_support._agent(last_message=review_support.REVIEW_APPROVED_MESSAGE)
        bought = self._ticks(github, issue, run_agent=approval, head_shas=UNFIXED_HEAD)
        self.assertIn(WORDED_ASK, bought[RUN_AGENT].call_args.args[1])
        self.assertEqual(self._recorded(github, SPAWN_EVENT, ROLE_FIELD), [ROLE_REVIEWER, ROLE_REVIEWER])
        self.assertIn((ISSUE, review_support.LABEL_DOCUMENTING), github.label_history)

    def _assert_bought_reviewer(self, github, issue, stop: _Stop) -> None:
        """The operator's continue buys one fresh reviewer, no developer; that one is stopped again."""
        self._continues(issue, CONTINUE_ID)
        bought = self._ticks(github, issue, run_agent=stopped_cli(stop))[RUN_AGENT]
        bought.assert_called_once()
        self.assertEqual(bought.call_args.args[0], CODEX)
        self.assertIsNone(bought.call_args.kwargs["options"].resume_session_id)
        self.assertEqual(self._recorded(github, SPAWN_EVENT, ROLE_FIELD), [ROLE_REVIEWER, ROLE_REVIEWER])
        # The round stays unspent across both stops.
        self.assertEqual(
            self._pinned(github, PARK_REASON, AGENT_RUNS_USED, REVIEW_ROUND, "dev_session_id"),
            (stop.reason, 2, 0, review_support.DEV_SESSION),
        )
        self.assertGreaterEqual(github.pinned_data(ISSUE)["last_action_comment_id"], CONTINUE_ID)
        reasons = self._recorded(github, PARK_EVENT, REASON_FIELD)
        self.assertEqual(reasons, [stop.reason, stop.reason])


class ProviderStopScopeTest(unittest.TestCase, CodexReviewTicks):
    """Only a reviewer run that ended on a provider stop parks on it, behind the timeout and interruption guards."""

    def test_only_a_run_ended_on_a_stop_parks(self) -> None:
        for agent_result, event_reason, kept in NOT_PROVIDER_STOPS:
            with self.subTest(event_reason=event_reason, stdout=agent_result.stdout):
                github, issue = self._seeded()
                self._ticks(github, issue, run_agent=agent_result)
                self.assertEqual(self._recorded(github, PARK_EVENT, REASON_FIELD), [event_reason])
                self.assertEqual(self._pinned(github, PARK_REASON), (kept,))
                self._assert_names_no_stop(github)

    def test_quoted_limit_does_not_hold_an_approval(self) -> None:
        # A completed review approving the head while it quotes the provider's
        # limit is an approval like any other.
        github, issue = self._seeded()
        approval = review_support._agent(
            last_message=f"{LIMIT_MENTION}\n\n{review_support.REVIEW_APPROVED_MESSAGE}",
            stdout=COMPLETED_MENTION_STDOUT,
        )
        self._ticks(github, issue, run_agent=approval, head_shas=UNFIXED_HEAD)
        self.assertEqual(_events(github, PARK_EVENT), [])
        self.assertIn((ISSUE, review_support.LABEL_DOCUMENTING), github.label_history)

    def test_interrupted_limit_run_writes_nothing(self) -> None:
        # A reviewer the shutdown sweep killed is answered ahead of the limit
        # its stream ended on: no park, no notice, and no flags written.
        github, issue = self._seeded()
        killed = review_support._agent(
            interrupted=True, exit_code=-signal.SIGTERM, stdout=_streams.CAPTURED_LIMIT_STDOUT,
        )
        self._ticks(github, issue, run_agent=killed)
        self.assertEqual((_events(github, PARK_EVENT), github.posted_comments), ([], []))
        self.assertEqual(self._pinned(github, AWAITING_HUMAN), (None,))

    def _assert_names_no_stop(self, github) -> None:
        """The last notice names neither provider stop."""
        notice = github.posted_comments[-1][1]
        self.assertNotIn(LIMIT_HEADLINE, notice)
        self.assertNotIn(FLAG_HEADLINE, notice)


if __name__ == "__main__":
    unittest.main()
