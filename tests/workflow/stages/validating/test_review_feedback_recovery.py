# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A later tick's handoff takes the feedback post an earlier one made for the very request it hands over, and only it.

A post closes on a receipt naming the request it was posted for -- its round,
subject, evidence claim, verdict, and feedback -- so the same findings returned again over
another subject, the round reset, never take the earlier request's post,
which stands above the report and the evidence the later request was
reviewed over.

Of the line a post opens on, only the round is held to the request's: the
reviewer it names and the round cap it counts to are configuration, so a post
whose response was lost, or one left unanchored, is found across a restart
that configured either otherwise, and never posted twice.

What a found post is held to beyond its words -- its author, the thread read
whole -- is in `test_review_handoff_commits.py` and `test_review_handoffs.py`.
"""
from __future__ import annotations

import contextlib
import operator
import unittest
from functools import partial
from itertools import product
from unittest.mock import patch

from orchestrator import config
from orchestrator.workflow.engine import verification_settlement_state as _settlement_state
from tests.support import task_snapshots
from tests.workflow.fixtures import LABEL_FIXING, _agent
from tests.workflow.stages.validating import (
    disposed_verdict_test_support as _disposed,
    raw_feedback_test_support as _raw,
    resumed_verdict_test_support as _resumed,
    review_handoff_test_support as _support,
    review_verdict_readings as _read,
    review_verdict_test_support as _world,
    review_write_test_support as _roads,
)

PR_COMMENT = "pr_comment"

# The one numbered finding of the feedback whose post is lost, that feedback
# as persisted, and the records its review is: one batch, and that finding's.
_PRESERVE = "1. Preserve the format of that log line."
_PERSISTED = f"Failure: example log line\n\n{_PRESERVE}"
_ONE_REVIEW = ("review_batch", "review_finding")

SET_LABEL = "set_workflow_label"

# Guidance a replay carries, numbered as a finding is, and a reply scoring both items.
_GUIDANCE = "2. Also rename the flag."
_BOTH = '{"1": {"score": 4, "explanation": "Real bug."}, "2": {"score": 5, "explanation": "Mine."}}'
_FIXED = _support.developer().last_message
_BOTH_SCORED = f"ANALYTICS: finding-assessments v1 {_BOTH}\n{_FIXED}"
_UNDELIVERED = (None, "undelivered")


def _loses_the_post(case, reply: str) -> None:
    """The tick whose reviewer returned `reply`, its feedback post taken with its response lost."""
    lost = RuntimeError("response lost")
    loses = _support.RefusesOnce(case.github.pr_comment, _support.FEEDBACK_NOTICE, lands=True, answers=lost)
    with patch.object(case.github, PR_COMMENT, loses):
        case.returns(reply, **_disposed.fixing())


def _review_events(case) -> tuple:
    """The events of the review records on `case`'s analytics sink, oldest first."""
    return tuple(record["event"] for record in task_snapshots.reviews(case.analytics_sink))


def _reviewed_over(case) -> tuple:
    """The head and report each finding assessment on `case`'s sink names, then those of the one review batch."""
    reviewed = operator.itemgetter("head", "report")
    assessed = task_snapshots.reviews(case.analytics_sink, ("finding_assessment",))
    batch = task_snapshots.reviews(case.analytics_sink)[0]
    return list(map(reviewed, assessed)), [reviewed(batch)]


def _returns_again(case) -> int:
    """The same findings returned over another subject, the round reset, their post refused; the evidence's comment.

    A later report is settled, the round reset, and the change request
    returned again in the very words over the subject that report makes,
    claiming evidence settled for it; its tick's feedback post is refused, so
    nothing is handed over. The answer is the comment that evidence's
    artifact stands at on the pull request.
    """
    _read.settles_a_later_report(case)
    _roads.Writes({"review_round": 0})(case)
    decision = case.seeds(evidence=True)
    refuses = _support.RefusesOnce(case.github.pr_comment, _support.FEEDBACK_NOTICE, lands=False)
    with patch.object(case.github, PR_COMMENT, refuses):
        case.hands_over(decision)
    return _settlement_state.read_current_evidence(case.github.read_pinned_state(case.issue)).comment_id


# A request a tick persisted, and how a
# tick before this one left its feedback post: taken, its response lost, and
# receipted. Then how the post is left, beside
# the tick's own, and the findings that post quotes.
_UNANCHORED = (
    (
        "persisted concise, posted receipted, its response lost",
        partial(_loses_the_post, reply=_world.FAILED_REQUEST),
        None,
        _world.CONCISE_FAILURE,
    ),
)

# What a restart between a feedback post and the tick finishing its request
# configures: nothing new, a higher round cap, or another reviewer -- each but
# the first rewording the line the post opens on.
_RESTARTS = (
    ("as posted", contextlib.nullcontext),
    ("the round cap raised", partial(patch.object, config, "MAX_REVIEW_ROUNDS", config.MAX_REVIEW_ROUNDS + 1)),
    ("another reviewer named", partial(patch.object, config, "REVIEW_AGENT", "another-reviewer")),
)


class AnotherRequestTest(_support.HandoffWorld, unittest.TestCase):
    """A post made for one request is never taken for another returned in the same words."""

    def test_another_requests_post_is_never_taken(self) -> None:
        # A request handed over beside its post; then a later report, the
        # round reset, and the same findings returned over that subject with
        # fresh evidence, their post refused. A later tick does not take the
        # first request's post, which stands above that evidence: it posts
        # this request's own and hands it over beside that post.
        self.hands_over_unlaunched()
        evidence = _returns_again(self)
        relabel = _world.AnotherRoadBehind(
            self, SET_LABEL, partial(operator.eq, LABEL_FIXING), _support.HandoffWorld.remembers,
        )

        with relabel.patched():
            ran = self.hands_over()

        posted = [said.id for said in self.feedback_posts()]
        anchor = self.remembered[_support.ANCHOR]
        self.assertEqual(
            (ran.call_count, len(posted), anchor, anchor > evidence),
            (1, 2, posted[-1], True),
        )


class LegacyPostTest(_resumed.ResumedVerdictWorld, unittest.TestCase):
    """A request is found in the words a tick before this one posted it in, and never posted twice."""

    def test_a_legacy_post_is_found(self) -> None:
        # The request was persisted with its findings concise, and its
        # feedback post is on the pull request with no id anchored: receipted,
        # its response lost -- and a restart
        # may since have configured another reviewer or round cap than the
        # line the post opens on names. The tick finishing it posts nothing
        # again: it hands the request over beside that post, and resumes the
        # one developer on the concise findings.
        for (name, *left), (restart, reconfigures) in product(_UNANCHORED, _RESTARTS):
            with self.subTest(name, restart=restart):
                self.setUp()
                self._finds_it(reconfigures, left)

    def test_the_feedback_goes_out_as_persisted(self) -> None:
        # Findings a reply indents persist unindented, words a second formatting would change: they go out so.
        # The one review batch the live return recorded names its finding by
        # the receipt the post carries and the item's number, through the
        # recovered handoff and the replay to a fresh developer.
        post = self._loses_a_review()
        self.assertEqual(self.pinned()[_world.RETURNED_VERDICT]["feedback"], _PERSISTED)
        times_out = _disposed.fixing()
        times_out[_world.RUN_AGENT] = [_agent(session_id=_world.DEV_SESSION, timed_out=True)]

        handed = self.finishes(**times_out)[_world.RUN_AGENT].call_args.args[1]
        self.asks_to_continue()
        replayed = self.fixes(**_disposed.fixing()).call_args.args[1]
        self.assertEqual(_raw.handed(self, handed, _PERSISTED), ((_PERSISTED,), True))
        self.assertEqual(_raw.quotes(replayed, post), (True, False))
        self.assertIn(self._names_the_finding(post, replayed), replayed)

    def test_a_handoff_to_a_fresh_developer(self) -> None:
        # The one developer's session retired by its silent parks, the
        # recovered handoff launches a fresh one directly beside the post
        # already made: handed the finding the live return's one batch names
        # by that post's receipt.
        post = self._loses_a_review()
        _roads.Writes({"silent_park_count": 2})(self)

        ran = self.finishes(**_disposed.fixing())[_world.RUN_AGENT]
        resumed = ran.call_args.kwargs["options"].resume_session_id
        self.assertEqual((ran.call_count, resumed), (1, None))
        self.assertEqual(self.feedback_posts(), [post])
        self._names_the_finding(post, ran.call_args.args[1])

    def test_a_replay_scores_only_reviewer_items(self) -> None:
        # The developer handed the request timed out, and a continue carrying
        # guidance replays it to a fresh one, asked about the reviewer's item
        # alone: that score is kept under the post's receipt, the guidance's not,
        # beside the head and report that review read.
        post = self._loses_a_review()
        run = _disposed.fixing()
        run[_world.RUN_AGENT] = [_agent(session_id=_world.DEV_SESSION, timed_out=True)]
        self.finishes(**run)
        self.asks_to_continue(f"{_resumed.CONTINUE}\n\n{_GUIDANCE}")
        run[_world.RUN_AGENT] = [_agent(session_id=_world.DEV_SESSION, last_message=_BOTH_SCORED)]
        replayed = self.fixes(**run)
        prompt = replayed.call_args.args[1]
        self.assertIsNone(replayed.call_args.kwargs["options"].resume_session_id)
        self.assertIn(_GUIDANCE, prompt)
        self.assertIn(task_snapshots.ASKED, prompt)
        finding = f"{self._names_the_finding(post, prompt)}#1"
        self.assertEqual(task_snapshots.scored(self.analytics_sink), [(finding, 4), _UNDELIVERED])
        self.assertEqual(*_reviewed_over(self))

    def _loses_a_review(self) -> str:
        """A live change request recorded on the sink, its findings indented in the reply, its post's response lost.

        The answer is that post, the one the request was given.
        """
        self.analytics_sink = self.enterContext(task_snapshots.collection(True))
        _loses_the_post(self, _world.DECLARED_ALONE.replace("\n\nVERDICT:", f"\n\n    {_PERSISTED}\n\nVERDICT:"))
        self.assertEqual(_review_events(self), _ONE_REVIEW)
        posts = self.feedback_posts()
        self.assertEqual(len(posts), 1)
        return posts[0]

    def _names_the_finding(self, post: str, handed: str) -> str:
        """Still the one review batch the live return recorded, its finding named by `post`'s receipt and its number.

        The finding reaches the developer `handed` was given, so the reference
        names the very finding that developer reads, and nothing after the
        live return recorded another. The answer is the receipt.
        """
        receipt = post.partition("sha256=")[2].partition("-->")[0]
        self.assertIn(_PRESERVE, handed)
        self.assertEqual(_review_events(self), _ONE_REVIEW)
        batch, finding = task_snapshots.reviews(self.analytics_sink)
        self.assertEqual((batch["review_ref"], batch["count"]), (receipt, 1))
        self.assertEqual(finding["finding_ref"], f"{receipt}#1")
        self.assertEqual(finding["finding"]["text"], _PRESERVE)
        return receipt

    def _finds_it(self, reconfigures, left) -> None:
        """Leave the post `left` describes, and finish its request under what `reconfigures` sets; it is found."""
        leaves, posts, quoted = left
        leaves(self)
        if posts is not None:
            posts(self)

        with reconfigures():
            ran = self.finishes(**_disposed.fixing())[_world.RUN_AGENT]

        self.assertEqual(
            (
                ran.call_count,
                _raw.handed(self, ran.call_args.args[1], _world.CONCISE_FAILURE),
                self.waiting(),
            ),
            (1, ((quoted,), True), None),
        )


if __name__ == "__main__":
    unittest.main()
