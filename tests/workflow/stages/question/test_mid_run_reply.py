# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A reply a human writes while the question agent is out is answered once.

The park that ends a run posts its notice minutes after the thread the run was
handed was read, so the notice lands above anything written in between. Where
a case has the agent double post trusted comments, it posts them through the
client, so their ids are minted the way GitHub's are: above the thread the run
started on and below the notice the park then posts. A single such comment the
next tick has to hand to the question agent as a reply, and the tick after it
has nothing left to read: neither the reply again nor either of the stage's own
notices. Several are a backlog: each tick hands over, oldest first, as many as
its prompt delivers within its bounds, the rest wait for the ticks after it,
and the ticks run out once every one has been handed over once.

A park over such a reply leaves its own notice above the mark too, so the reply
reader is what keeps that notice from being answered: it knows the stage's own
comments by the id the ledger recorded, and only below the oldest id a full
ledger still holds by our login's marker on a whole notice's shape as well. The
pinned comment it knows by its id, so a human quoting that comment's marker is
still read.
"""
from __future__ import annotations

import operator
import unittest
from functools import partial
from unittest.mock import MagicMock, patch

from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.workflow.engine import (
    agent_diagnostics as _agent_diagnostics,
    comments as _comments,
    conversation_prompts as _conversation_prompts,
)
from orchestrator.workflow.stages.question import session as _session
from tests.support.fakes import FakeComment, FakeGitHubClient, FakeUser, make_issue
from tests.workflow.fixtures import (
    _TEST_SPEC,
    BACKEND_CLAUDE,
    KEY_AWAITING_HUMAN,
    KEY_LAST_ACTION_COMMENT_ID,
    LABEL_QUESTION,
    _agent,
)
from tests.workflow.interleaving import _RacesPastTheStep
from tests.workflow.stages.question.question_conversation_test_support import (
    _QuestionWorkflowMixin,
)

_ISSUE_NUMBER = 650
_SESSION = "q-sess-mid-run"
_TRUSTED_AUTHOR = "geserdugarov"
_RUN_AGENT = "run_agent"

_EARLIER_COMMENT = "the thread before the run: which module owns retries?"
_MID_RUN_REPLY = "while you look: retries moved to the scheduler last week"
_FIRST_ANSWER = "first answer: retries live in the runner"
_SECOND_ANSWER = "second answer: then the scheduler owns them"
_UNEXPECTED = "nothing is left to answer"
# Longer on its own than the 4000-character tail the full prompt's excerpt keeps.
_LONG_ANSWER = ("the runner retries, then the scheduler does; " * 100).rstrip()
_LONG_REPLY_QUESTION = "why do these retries all fail?"
_LONG_REPLY = "ERROR retry exhausted\n" * 1000 + _LONG_REPLY_QUESTION
# What Linux takes as one argument (32 pages of 4 KiB), and a log one line past
# it: three bytes a character in UTF-8, so it is still a comment GitHub takes,
# at 65,536 characters at most.
_ARGUMENT_BYTES = 131072
_THREE_BYTE_LINE = "\u8d85\u65f6\u9519\u8bef\n"
_LOG_REPLY = (
    _THREE_BYTE_LINE * (_ARGUMENT_BYTES // len(_THREE_BYTE_LINE.encode()) + 1) + _LONG_REPLY_QUESTION
)
# Two replies each within the excerpt's bound, past it together.
_RETRY_REPLY = "is this retry the runner's? " * 100
_BACKOFF_REPLY = "or is this backoff the scheduler's? " * 60
# A reply that fills the excerpt's bound on its own, rendered under its author.
_EXCERPT_CHARS = 4000
_FULL_EXCERPT = "x" * (_EXCERPT_CHARS - len(f"@{_TRUSTED_AUTHOR}: "))
# The same, opening on the question it asks.
_OPENING_QUESTION = "why did this retry time out?\n"
_FILLS_THE_EXCERPT = _OPENING_QUESTION + _FULL_EXCERPT[len(_OPENING_QUESTION):]
_AFTER_PARK = "and after your notice: does the backoff retry too?"
# Replies each within the excerpt's bound, past what one argument takes together.
_WIDE_LINES = 780
_WIDE_COUNT = 13
_WIDE_TAGS = tuple(f"which of these is reply {number}?" for number in range(_WIDE_COUNT))
_WIDE_REPLIES = tuple(_THREE_BYTE_LINE * _WIDE_LINES + tag for tag in _WIDE_TAGS)
_TICKS = 5
# An issue body near what one argument takes and an answer, both three bytes a
# character, then two replies the excerpt cannot show together.
_WIDE_BODY_CHARS = 41000
_WIDE_BODY = "\u554f" * _WIDE_BODY_CHARS
_WIDE_ANSWER_CHARS = 2100
_WIDE_ANSWER = "\u7b54" * _WIDE_ANSWER_CHARS
_HALF_EXCERPT = _EXCERPT_CHARS // 2 - len(f"@{_TRUSTED_AUTHOR}: ")
_HALF_EXCERPT_TAGS = ("which retry is yours?", "which backoff is yours?")
_HALF_EXCERPT_REPLIES = tuple(tag.rjust(_HALF_EXCERPT, "x") for tag in _HALF_EXCERPT_TAGS)
# A body leaving one argument room for a short reply and one of two wide ones
# the excerpt would show together with it.
_NEAR_FULL_BODY_CHARS = 42500
_NEAR_FULL_BODY = "\u554f" * _NEAR_FULL_BODY_CHARS
_NARROW_CHARS = 600
_NARROW_REPLIES = ("who sets the retry budget?", "\u7532" * _NARROW_CHARS, "\u4e59" * _NARROW_CHARS)
# A body's characters, one and three bytes wide, and a reply of two of the
# wide kind, so no cut of a byte or two keeps any of it. Built under the one
# repo the tick prompts for, so no tracked-repos block weighs on it.
_NARROW_CHAR = "."
_WIDE_CHAR = "\u554f"
_WIDE_QUESTION = "\u8c01\uff1f"
_DEFAULT_SPECS = "orchestrator.config.default_repo_specs"
# Mid-run replies a recovery shows one a tick, more of them than the cut-down
# ledger below holds notices for once each has been answered.
_BACKLOG_TAGS = tuple(f"which retry is backlog reply {number}?" for number in range(5))
_BACKLOG_REPLIES = tuple(tag.rjust(_HALF_EXCERPT, "x") for tag in _BACKLOG_TAGS)
_BACKLOG_TICKS = len(_BACKLOG_REPLIES) + 1
_LEDGER_CAP = 3
_ORCH_COMMENT_ID_CAP = "_ORCH_COMMENT_ID_CAP"
_FOLLOW_UP_OPENER = "The human replied on the issue thread."
_CORRECTED = "the thread before the run, corrected: which module owns backoff?"
_RETAINED_CHECKOUT = "_retained_checkout"

_FRESH = "fresh"
_RESUME = "resume"

_LEDGER = "orchestrator_comment_ids"
_LEDGERED = "a notice of ours the ledger holds"
_SHARED_ACCOUNT = "typed by the human who owns the token"
_MARKER = _comments._ORCH_COMMENT_MARKER
_QUOTES_MARKER = f"why does your notice carry `{_MARKER}`?"
_PASTES_NOTICE = f"which module do you mean? you wrote:\n\n{_FIRST_ANSWER}\n\n{_MARKER}"
_EVICTED_NOTICE = f"@{_TRUSTED_AUTHOR} question agent responded:\n\n> {_FIRST_ANSWER}\n\n{_MARKER}"
_SHARED_READS = (_SHARED_ACCOUNT, _QUOTES_MARKER, _PASTES_NOTICE)
_ASKS_ABOUT_MARKER = f"what does {_MARKER} mean?"
_ENDS_ON_MARKER = f"does your parser recognize this?\n\n{_MARKER}"
# An answer about the marker: the notice quoting it gets no trailer of its own.
_MARKER_ANSWER = f"the marker {_MARKER} is hidden"
_EVICTED_ANSWER = f"@{_TRUSTED_AUTHOR} question agent responded:\n\n> {_MARKER_ANSWER}"
# Notices that went out under handles no longer configured, each with a count.
_EVICTED_TIMEOUT = (
    "@alice @bob question agent timed out after 1800s; manual intervention needed. "
    f"The per-issue worktree is left intact for inspection.\n\n{_MARKER}"
)
_EVICTED_DIRTY = (
    "@alice question agent left 2 uncommitted change(s) but this stage is read-only; "
    f"refusing to push. Reset the worktree before resuming.\n\n- `retry.py`\n- `backoff.py`\n\n{_MARKER}"
)
# The setting the reader runs under, and a handle none of the notices here mentions.
_CONFIGURED_MENTIONS = "orchestrator.config.HITL_MENTIONS"
# Every author trusted, then the humans alone, which leaves none of the stage's
# notices in the history a recovery quotes.
_ALLOWED_AUTHORS = "orchestrator.config.ALLOWED_ISSUE_AUTHORS"
_ALLOWLISTS = ((), (_TRUSTED_AUTHOR,))
_OTHER_MENTIONS = "@carol"
# Questions naming the stage the way none of its notices goes on.
_NAMES_THE_STAGE = f"@{_TRUSTED_AUTHOR} question agent docs: what does {_MARKER} mean?"
_NAMES_A_NOTICE = f"@{_TRUSTED_AUTHOR} question agent left a note: is {_MARKER} its end?"
# Questions going on from a count the way neither notice that carries one does.
_NAMES_A_COUNT = f"@{_TRUSTED_AUTHOR} question agent left 2 different answers. Why do both include {_MARKER}?"
_NAMES_A_TIMEOUT = f"@{_TRUSTED_AUTHOR} question agent timed out after 30s twice: is {_MARKER} why?"
# Notices of ours with a stderr tail, as the diagnostics writer renders one
# under either of its exit-code lines, and an answer of several lines.
_SILENT = "question agent produced no output (likely a session-resume failure); manual intervention needed."
_DIAGNOSED_AS = "Question agent"
_STDERR = "boom\n\nagain"
_EXITED = _agent_diagnostics._format_stderr_diagnostics(_agent(exit_code=1, stderr=_STDERR), _DIAGNOSED_AS)
_KILLED = _agent_diagnostics._format_stderr_diagnostics(
    MagicMock(stderr=_STDERR, exit_code=1, terminal_failure=MagicMock(process_exit_code=None)), _DIAGNOSED_AS,
)
_EVICTED_SILENT = f"@alice {_SILENT}{_EXITED}\n\n{_MARKER}"
_EVICTED_KILLED = f"@alice {_SILENT}{_KILLED}\n\n{_MARKER}"
# A notice of ours listing ten of twelve files, one of them named with a
# backtick and one ending on a backslash, as the writer escapes them.
_LISTED_FILES = "\n".join((
    r"- `odd\`name.py`", r"- `dir\`", *(f"- `file_{number}.py`" for number in range(8)), "- ... (2 more)",
))
_EVICTED_LISTED = (
    "@alice question agent left 12 uncommitted change(s) but this stage is read-only; refusing to push. "
    f"Reset the worktree before resuming.\n\n{_LISTED_FILES}\n\n{_MARKER}"
)
_EVICTED_LINES = f"@alice question agent responded:\n\n> {_FIRST_ANSWER}\n> \n> {_SECOND_ANSWER}\n\n{_MARKER}"
# A whole notice of ours pasted back with a question of the human's after
# it, between its quote and its trailer, or on its exit-code line.
_FOLLOWS_A_NOTICE = f"{_EVICTED_NOTICE}\n\nwhich file sets the retry budget?"
_SPLITS_A_NOTICE = (
    f"@{_TRUSTED_AUTHOR} question agent responded:\n\n> {_FIRST_ANSWER}\n\nwhich file sets it?\n\n{_MARKER}"
)
_EXTENDS_AN_EXIT = f"@{_TRUSTED_AUTHOR} {_SILENT}{_EXITED} -- why did it exit so?\n\n{_MARKER}"
_EXTENDS_A_FILE = _EVICTED_DIRTY.replace("- `retry.py`", "- `retry.py` why did this one change?")
# Comments of our login's below the one the ledger holds: notices of ours it
# let go of, then questions carrying the marker.
_EVICTED = (
    _EVICTED_NOTICE, _EVICTED_ANSWER, _EVICTED_TIMEOUT, _EVICTED_DIRTY, _EVICTED_SILENT, _EVICTED_KILLED,
    _EVICTED_LINES, _EVICTED_LISTED,
)
_MARKED_QUESTIONS = (
    _ASKS_ABOUT_MARKER, _ENDS_ON_MARKER, _NAMES_THE_STAGE, _NAMES_A_NOTICE, _NAMES_A_COUNT, _NAMES_A_TIMEOUT,
    _FOLLOWS_A_NOTICE, _SPLITS_A_NOTICE, _EXTENDS_AN_EXIT, _EXTENDS_A_FILE,
)
# A file the agent left behind, named across two lines.
_FILE_ACROSS_LINES = "retry\nbudget.py"
# The first run leaving no file behind, then that one, under each allowlist.
_LEFT_BEHIND = ((), (_FILE_ACROSS_LINES,))
_BACKLOG_CASES = tuple((dirty, allowed) for dirty in _LEFT_BEHIND for allowed in _ALLOWLISTS)
_BELOW_THE_FLOOR = (*_EVICTED, *_MARKED_QUESTIONS)
# The pinned record's marker, quoted as live records spell it.
_ASKS_ABOUT_STATE = "what does `<!--orchestrator-state` in your record mean?"


def _commented(gh: FakeGitHubClient, issue, body: str, login: str = _TRUSTED_AUTHOR) -> FakeComment:
    """Append one comment under an id the client mints, as GitHub would."""
    posted = FakeComment(id=gh.next_reply_id(issue), body=body)
    posted.user = FakeUser(login)
    issue.comments.append(posted)
    return posted


def _seeded(road: str, reply: str = _EARLIER_COMMENT, session_id: str | None = _SESSION):
    """An issue on the question road, its thread opening on `reply`.

    On the resume road it is parked awaiting that reply, under `session_id`;
    None is a backend that never handed one back.
    """
    gh = FakeGitHubClient()
    issue = make_issue(_ISSUE_NUMBER, label=LABEL_QUESTION, body="where do retries live?")
    gh.add_issue(issue)
    earlier = _commented(gh, issue, reply)
    if road == _RESUME:
        gh.seed_state(
            issue.number,
            awaiting_human=True,
            last_action_comment_id=earlier.id - 1,
            question_agent=BACKEND_CLAUDE,
            question_session_id=session_id,
            park_reason="question_answer",
        )
    return gh, issue


class _CommentsMidRun:
    """An agent run during which a human comments on the issue, `replies` in turn."""

    def __init__(
        self, gh: FakeGitHubClient, issue, answer: str, session_id: str, replies: tuple = (_MID_RUN_REPLY,),
    ) -> None:
        self._gh = gh
        self._issue = issue
        self.answer = answer
        self._session_id = session_id
        self._replies = replies
        self.comment: FakeComment | None = None

    def __call__(self, *_args, **_kwargs):
        for reply in self._replies:
            self.comment = _commented(self._gh, self._issue, reply)
        return _agent(session_id=self._session_id, last_message=self.answer)


class _QuestionTicks(_QuestionWorkflowMixin):
    """Question ticks read back as the prompts they launched."""

    def _prompts_until_idle(self, gh: FakeGitHubClient, issue, ticks: int = _TICKS, **agent_fields) -> list[str]:
        """Every prompt the ticks launch, until one finds nothing to answer."""
        prompts: list[str] = []
        for _ in range(ticks):
            launched = self._run_question(gh, issue, run_agent=_agent(last_message=_SECOND_ANSWER, **agent_fields))
            if not launched[_RUN_AGENT].called:
                return prompts
            prompts.append(launched[_RUN_AGENT].call_args.args[1])
        self.fail("the ticks never ran out of replies")

    def _body_leaving_a_byte(self, issue) -> str:
        """A body leaving one argument a single byte for the conversation, wide characters as far as they go."""
        issue.body = _NARROW_CHAR
        spare = _ARGUMENT_BYTES - len(
            _conversation_prompts._build_question_prompt(_TEST_SPEC, issue, "?", [_TEST_SPEC]).encode(),
        )
        width = len(_WIDE_CHAR.encode())
        return _WIDE_CHAR * (spare // width) + _NARROW_CHAR * (spare % width)

    def _recovery_prompt(self, gh: FakeGitHubClient, issue) -> str:
        """The prompt of the next tick, a fresh agent's, there being no session to resume."""
        launched = self._run_question(gh, issue, run_agent=_agent(last_message=_SECOND_ANSWER))
        launch = launched[_RUN_AGENT].call_args
        self.assertIsNone(launch.kwargs["options"].resume_session_id)
        return launch.args[1]


class QuestionMidRunReplyTest(unittest.TestCase, _QuestionTicks):
    """The comment is the next round's reply, and nothing is read twice."""

    def test_a_mid_run_reply_is_the_next_reply(self) -> None:
        for road in (_FRESH, _RESUME):
            with self.subTest(road=road):
                self._converse(*_seeded(road))

    def test_reader_drops_ours_by_ledger(self) -> None:
        # Ours is told apart by the id the ledger recorded at the post, as the
        # bounded walk tells it -- never by author, since a token shared with a
        # human's account writes their replies under the orchestrator's own
        # login, nor by marker, which that human can quote, or paste back
        # with a whole notice of ours. Only below the oldest id a full ledger
        # holds, where it may have let a notice of ours go, does our login's
        # marker say ours as well, and then only on a comment that is one of
        # this stage's notices whole, under whatever handles it mentions,
        # wherever the marker sits: a question carrying it there is still
        # read, a notice pasted back with a question added included.
        for mentions in (f"@{_TRUSTED_AUTHOR}", _OTHER_MENTIONS):
            for cap, read in ((1, ()), (2, _EVICTED)):
                with (
                    self.subTest(full=cap == 1, mentions=mentions),
                    patch.object(_comments, _ORCH_COMMENT_ID_CAP, cap),
                    patch(_CONFIGURED_MENTIONS, mentions),
                ):
                    self.assertEqual(
                        self._read_past_a_ledger_of_one(),
                        [_EARLIER_COMMENT, *read, *_MARKED_QUESTIONS, *_SHARED_READS],
                    )

    def test_a_state_marker_quote_is_read_once(self) -> None:
        # The pinned comment is known by its id, so a human asking about its
        # marker mid-run is answered like any reply, on a resume and on a
        # recovery. Asked before the first round, when there is no pinned
        # comment yet for that round's read to know by its id, it is history
        # like the rest of that read, and no later tick runs on it.
        for session_id in (_SESSION, ""):
            with self.subTest(session_id=session_id):
                seeded = _seeded(_FRESH)
                mid_run = _CommentsMidRun(*seeded, _FIRST_ANSWER, session_id, (_ASKS_ABOUT_STATE,))
                self._run_question(*seeded, run_agent=MagicMock(side_effect=mid_run))

                prompts = self._prompts_until_idle(*seeded)

                self.assertEqual([prompt.count(_ASKS_ABOUT_STATE) for prompt in prompts], [1])
        with self.subTest(before_the_run=True):
            seeded = _seeded(_FRESH, _ASKS_ABOUT_STATE)
            self._run_question(*seeded, run_agent=_agent(session_id=_SESSION, last_message=_FIRST_ANSWER))

            self.assertEqual(self._prompts_until_idle(*seeded), [])

    def test_a_sessionless_rerun_quotes_the_reply(self) -> None:
        # A run that hands back no session id is answered by a fresh agent on
        # the full prompt, whose excerpt keeps only the thread's tail -- and
        # the long answer posted above the reply would fill all of it.
        gh, issue = _seeded(_FRESH)
        self._park_over_a_mid_run_reply(gh, issue, _CommentsMidRun(gh, issue, _LONG_ANSWER, ""))

        rerun = self._run_question(gh, issue, run_agent=_agent(last_message=_SECOND_ANSWER))

        launch = rerun[_RUN_AGENT].call_args
        self.assertIsNone(launch.kwargs["options"].resume_session_id)
        self.assertEqual(launch.args[1].count(_MID_RUN_REPLY), 1)
        idle = self._run_question(gh, issue, run_agent=_agent(last_message=_UNEXPECTED))
        idle[_RUN_AGENT].assert_not_called()

    def _read_past_a_ledger_of_one(self) -> list[str]:
        """The replies read off a thread of shared-account comments around an old notice of ours."""
        gh, issue = _seeded(_RESUME)
        posted = [
            _commented(gh, issue, body, gh.bot_login)
            for body in (*_BELOW_THE_FLOOR, _LEDGERED, *_SHARED_READS)
        ]
        state = gh.read_pinned_state(issue)
        state.set(_LEDGER, [posted[len(_BELOW_THE_FLOOR)].id])

        replies = _session._consume_new_human_replies(gh, issue, state)

        self.assertEqual(state.get(KEY_LAST_ACTION_COMMENT_ID), posted[-1].id)
        return [reply.body for reply in replies]

    def _converse(self, gh: FakeGitHubClient, issue) -> None:
        """Park over a mid-run reply, answer it, then find nothing left."""
        self._park_over_a_mid_run_reply(gh, issue, _CommentsMidRun(gh, issue, _FIRST_ANSWER, _SESSION))

        answered = self._run_question(
            gh, issue, run_agent=_agent(session_id=_SESSION, last_message=_SECOND_ANSWER),
        )

        answered[_RUN_AGENT].assert_called_once()
        prompt = answered[_RUN_AGENT].call_args.args[1]
        self.assertIn(_MID_RUN_REPLY, prompt)
        self.assertNotIn(_FIRST_ANSWER, prompt)
        self.assertNotIn(_EARLIER_COMMENT, prompt)

        idle = self._run_question(gh, issue, run_agent=_agent(last_message=_UNEXPECTED))

        idle[_RUN_AGENT].assert_not_called()

    def _park_over_a_mid_run_reply(self, gh: FakeGitHubClient, issue, mid_run: _CommentsMidRun) -> None:
        """The first tick: the reply lands below the notice its park posts."""
        self._run_question(gh, issue, run_agent=MagicMock(side_effect=mid_run))

        self.assertTrue(gh.pinned_data(issue.number)[KEY_AWAITING_HUMAN])
        self.assertIn(mid_run.answer, issue.comments[-1].body)
        self.assertLess(mid_run.comment.id, issue.comments[-1].id)


class QuestionSessionlessRecoveryTest(unittest.TestCase, _QuestionTicks):
    """A reply answered by a fresh agent, the backend having kept no session.

    The reply is consumed off one read of the thread and the full prompt built
    off a later one, with the checkout prepared between them; the prompt is
    also a single argument to the agent's command line.
    """

    def test_a_recovery_reads_the_reply_as_edited(self) -> None:
        # A human correcting the reply while the checkout is prepared: the
        # agent answers the correction, which nothing will hand it again.
        gh, issue = _seeded(_RESUME, session_id=None)
        reply = next(comment for comment in issue.comments if comment.body == _EARLIER_COMMENT)
        # A fresh object under the same id, as a re-read after an edit returns.
        correct = partial(
            operator.setitem,
            issue.comments,
            issue.comments.index(reply),
            FakeComment(id=reply.id, body=_CORRECTED, user=reply.user),
        )

        with patch.object(
            _worktree_creation,
            _RETAINED_CHECKOUT,
            _RacesPastTheStep(_worktree_creation._retained_checkout, correct),
        ):
            prompt = self._recovery_prompt(gh, issue)

        self.assertIn(_CORRECTED, prompt)
        self.assertNotIn(_EARLIER_COMMENT, prompt)

    def test_a_recovery_keeps_the_thread_as_history(self) -> None:
        # A fresh agent remembers nothing of the round before, so the thread
        # it read goes ahead of the reply this one answers.
        gh, issue = _seeded(_FRESH, _EARLIER_COMMENT)
        self._run_question(gh, issue, run_agent=_agent(session_id="", last_message=_FIRST_ANSWER))
        _commented(gh, issue, _AFTER_PARK)

        prompt = self._recovery_prompt(gh, issue)

        self.assertIn(_EARLIER_COMMENT, prompt)
        self.assertLess(prompt.index(_EARLIER_COMMENT), prompt.index(_AFTER_PARK))

    def test_a_reply_is_cut_only_past_the_bound(self) -> None:
        # One as long as the excerpt's bound, rendered under its author, goes
        # whole -- the heading it goes under is not counted against that bound
        # -- so the question it opens on reaches the agent. A longer one is cut
        # like the rest of the conversation, from its head: the question at its
        # end reaches the agent, and the prompt stays a size a command line
        # takes.
        filled = self._recovery_prompt(*_seeded(_RESUME, _FILLS_THE_EXCERPT, session_id=None))
        cut = self._recovery_prompt(*_seeded(_RESUME, _LONG_REPLY, session_id=None))

        self.assertIn(f"@{_TRUSTED_AUTHOR}: {_FILLS_THE_EXCERPT}", filled)
        self.assertEqual(cut.count(_LONG_REPLY_QUESTION), 1)
        self.assertLess(len(cut), len(_LONG_REPLY))

    def test_a_reply_past_the_bound_waits_a_tick(self) -> None:
        # Written while the checkout is prepared, behind a consumed reply that
        # fills the bound on its own: it is not shown, so it is not read, and
        # the next tick hands it over.
        gh, issue = _seeded(_RESUME, _LONG_REPLY, session_id=None)
        posts = _RacesPastTheStep(
            _worktree_creation._retained_checkout, partial(_commented, gh, issue, _CORRECTED),
        )

        with patch.object(_worktree_creation, _RETAINED_CHECKOUT, posts):
            prompts = self._two_rounds(gh, issue)

        self.assertEqual(
            [[prompt.count(_LONG_REPLY_QUESTION), prompt.count(_CORRECTED)] for prompt in prompts],
            [[1, 0], [0, 1]],
        )

    def test_an_unquotable_reply_is_cut_on_resume(self) -> None:
        # A log past the bound on its own, behind a reply that fits: the
        # recovery shows the reply, and the session it opens is resumed on the
        # full prompt again, whose excerpt cuts the log from its head -- a
        # follow-up quoting it whole would outgrow what one argument takes.
        seeded = _seeded(_RESUME, session_id=None)
        _commented(*seeded, _LOG_REPLY)

        prompts = self._two_rounds(*seeded)

        shown = [prompt.count(_EARLIER_COMMENT) for prompt in prompts]
        asked = [prompt.count(_LONG_REPLY_QUESTION) for prompt in prompts]
        widest = max(len(prompt.encode()) for prompt in prompts)
        self.assertEqual([shown, asked], [[1, 0], [0, 1]])
        self.assertLess(widest, _ARGUMENT_BYTES)

    def test_replies_past_the_bound_wait_a_tick(self) -> None:
        # Two replies the bound cannot show together, each within it alone: the
        # older goes now, the newer next tick, and neither twice.
        gh, issue = _seeded(_RESUME, _RETRY_REPLY, session_id=None)
        _commented(gh, issue, _BACKOFF_REPLY)

        prompts = self._two_rounds(gh, issue)

        self.assertEqual(
            [[prompt.count(_RETRY_REPLY), prompt.count(_BACKOFF_REPLY)] for prompt in prompts],
            [[1, 0], [0, 1]],
        )

    def _two_rounds(self, gh: FakeGitHubClient, issue) -> list[str]:
        """The recovery's prompt, then the resume of the session it opened."""
        recovery = self._recovery_prompt(gh, issue)
        resumed = self._run_question(gh, issue, run_agent=_agent(last_message=_UNEXPECTED))
        return [recovery, resumed[_RUN_AGENT].call_args.args[1]]


class QuestionResumeBatchTest(unittest.TestCase, _QuestionTicks):
    """What a round does not show stays unread, and every prompt is one argument.

    Whichever prompt the next tick builds -- the full one again, or a follow-up
    to the session a recovery opened -- takes only as many of the replies left
    over as it can hand the agent within what a command line takes.
    """

    def test_replies_the_recovery_omits_stay_unread(self) -> None:
        # Two replies written mid-run, the first filling the bound on its own
        # and the second past it, then one after the park: the recovery shows
        # the first alone, and the other two reach the session it opens.
        seeded = _seeded(_FRESH)
        mid_run = _CommentsMidRun(*seeded, _FIRST_ANSWER, "", (_FULL_EXCERPT, _LONG_REPLY))
        self._run_question(*seeded, run_agent=MagicMock(side_effect=mid_run))
        _commented(*seeded, _AFTER_PARK)

        prompts = self._prompts_until_idle(*seeded)

        self.assertEqual(
            [sum(prompt.count(asked) for prompt in prompts) for asked in (_LONG_REPLY_QUESTION, _AFTER_PARK)],
            [1, 1],
        )

    def test_left_over_replies_go_in_batches(self) -> None:
        # Replies each within the bound but past what one argument takes
        # together: the recovery shows the first, and the session it opens is
        # handed the rest whole in follow-ups, as many to each as keep it one
        # argument.
        seeded = _seeded(_RESUME, session_id=None)
        for reply in _WIDE_REPLIES:
            _commented(*seeded, reply)

        prompts = self._prompts_until_idle(*seeded)

        widest = max(len(prompt.encode()) for prompt in prompts)
        asked = {sum(prompt.count(tag) for prompt in prompts) for tag in _WIDE_TAGS}
        self.assertLess(widest, _ARGUMENT_BYTES)
        self.assertEqual(asked, {1})
        self.assertEqual([_FOLLOW_UP_OPENER in prompt for prompt in prompts], [False, True, True])

    def test_a_recovery_prompt_stays_one_argument(self) -> None:
        # A recovery that leaves a reply over lets more of the answer above it
        # into the excerpt, three bytes a character under a body near what one
        # argument takes: the conversation gives way from its head, and the
        # reply the round answers stays whole.
        seeded = _seeded(_FRESH)
        seeded[1].body = _WIDE_BODY
        self._run_question(*seeded, run_agent=_agent(session_id="", last_message=_WIDE_ANSWER))
        for reply in _HALF_EXCERPT_REPLIES:
            _commented(*seeded, reply)

        prompts = self._prompts_until_idle(*seeded)

        widest = max(len(prompt.encode()) for prompt in prompts)
        asked = [sum(prompt.count(whole) for prompt in prompts) for whole in _HALF_EXCERPT_REPLIES]
        self.assertLess(widest, _ARGUMENT_BYTES)
        self.assertEqual(asked, [1, 1])

    def test_a_recovery_shows_what_one_argument_keeps(self) -> None:
        # Mid-run replies the excerpt would show together, under a body that
        # leaves one argument room for only some of them: the recovery takes
        # what both cuts leave whole, and the rest reach the session it opens.
        seeded = _seeded(_FRESH)
        seeded[1].body = _NEAR_FULL_BODY
        self._run_question(
            *seeded, run_agent=MagicMock(side_effect=_CommentsMidRun(*seeded, _FIRST_ANSWER, "", _NARROW_REPLIES)),
        )

        prompts = self._prompts_until_idle(*seeded)

        widest = max(len(prompt.encode()) for prompt in prompts)
        asked = [sum(prompt.count(reply) for prompt in prompts) for reply in _NARROW_REPLIES]
        self.assertLess(widest, _ARGUMENT_BYTES)
        self.assertEqual(asked, [1, 1, 1])

    def test_a_sessionless_backlog_reads_each_once(self) -> None:
        # Mid-run replies fresh agents answer one a tick, none of them keeping
        # a session: each round is asked to answer its own reply and no other
        # -- quoted under the heading that marks what a round answers, the
        # replies earlier rounds answered standing above it as history, which
        # an allowlist of the human alone keeps none of the stage's notices in
        # -- and the backlog runs out at the last. Each park leaves its notice
        # above the rest, past what the ledger holds (its bound cut down so a
        # handful of parks outgrows it), and the notices it lets go of are
        # never answered -- the first among them quoting an answer that
        # carries the marker, so no trailer of its own, and short enough to
        # ride along with the last reply if it were taken for one; or, where
        # the first run left a file named across two lines behind, listing
        # that file.
        for dirty_files, allowed in _BACKLOG_CASES:
            with self.subTest(dirty_files=dirty_files, allowed=allowed):
                seeded = _seeded(_FRESH)
                mid_run = _CommentsMidRun(*seeded, _MARKER_ANSWER, "", _BACKLOG_REPLIES)
                with patch.object(_comments, _ORCH_COMMENT_ID_CAP, _LEDGER_CAP), patch(_ALLOWED_AUTHORS, allowed):
                    self._run_question(*seeded, run_agent=MagicMock(side_effect=mid_run), dirty_files=dirty_files)
                    tails = [
                        prompt.rsplit(_conversation_prompts._QUESTION_REPLIES_HEADING, 1)[-1]
                        for prompt in self._prompts_until_idle(*seeded, ticks=_BACKLOG_TICKS, session_id="")
                    ]

                self.assertEqual(
                    [[tag for tag in _BACKLOG_TAGS if tag in tail] for tail in tails],
                    [[tag] for tag in _BACKLOG_TAGS],
                )
                # Read through the last reply and no further: none of the
                # notices above it was taken for one.
                self.assertEqual(
                    seeded[0].pinned_data(seeded[1].number)[KEY_LAST_ACTION_COMMENT_ID],
                    mid_run.comment.id,
                )

    def test_a_body_gives_way_for_the_reply(self) -> None:
        # A body leaving one argument a byte for the conversation, which the
        # first round's thread fits by its last character, then a mid-run
        # reply whose every character is wider than that: the body's tail
        # gives way for the reply, which reaches the agent whole.
        seeded = _seeded(_FRESH, _EARLIER_COMMENT)
        seeded[1].body = self._body_leaving_a_byte(seeded[1])
        first = MagicMock(side_effect=_CommentsMidRun(*seeded, _FIRST_ANSWER, "", (_WIDE_QUESTION,)))
        with patch(_DEFAULT_SPECS, return_value=[_TEST_SPEC]):
            self._run_question(*seeded, run_agent=first)
            prompt = self._recovery_prompt(*seeded)

        self.assertLess(len(first.call_args.args[1].encode()), _ARGUMENT_BYTES)
        self.assertLess(len(prompt.encode()), _ARGUMENT_BYTES)
        self.assertIn(_WIDE_QUESTION, prompt)

    def test_a_first_round_leaves_the_body_whole(self) -> None:
        # A body past what one argument takes on its own, on a first round,
        # which answers no reply: the whole conversation gives way, and the
        # body -- the question itself -- is left for the launch to refuse.
        seeded = _seeded(_FRESH)
        seeded[1].body = _WIDE_BODY * 2

        launched = self._run_question(*seeded, run_agent=_agent(last_message=_FIRST_ANSWER))

        prompt = launched[_RUN_AGENT].call_args.args[1]
        self.assertIn(seeded[1].body, prompt)
        self.assertNotIn(_EARLIER_COMMENT, prompt)


if __name__ == "__main__":
    unittest.main()
