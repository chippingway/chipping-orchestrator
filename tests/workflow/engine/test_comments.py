# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Both directions of the comment owner.

The write side keeps the ledger every "is this comment ours?" scan reads: one
bounded id list spanning both comment surfaces, plus the hidden marker that
outlives eviction from it.

The read side applies `ALLOWED_ISSUE_AUTHORS` to conversation excerpts.
An untrusted author's comment is dropped whole, including any URLs it carries,
and answers whether a notice is already said: a comment of ours carrying its
marker, never a copy of the marker under somebody else's login -- unless the
client knows no login, which reads the marker alone.
"""
from __future__ import annotations

import itertools
import unittest
from types import MappingProxyType
from unittest.mock import patch

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.pull_request_reports import ReportPresence
from orchestrator.workflow.engine import (
    comments,
    prompt_context as _prompt_context,
    report_publishing as _report_publishing,
)
from tests.support.fakes import (
    DEFAULT_BOT_LOGIN,
    FakeComment,
    FakeGitHubClient,
    FakePR,
    FakeUser,
    make_developer_report,
    make_issue,
)
from tests.workflow.engine import comment_trust_test_support as trust

_LEDGER_KEY = "orchestrator_comment_ids"
_LEDGER_ISSUE_NUMBER = 1010
_LEDGER_PR_NUMBER = 77
_THREAD_ISSUE_NUMBER = 1011
_SAID_ISSUE_NUMBER = 1012
_ISSUE_BODY = "picking up"

# A notice's marker, another episode's, and the account that pastes one under its own login.
_SAID_MARKER = "<!--orchestrator-test-notice:episode=1-->"
_UNSAID_MARKER = "<!--orchestrator-test-notice:episode=2-->"
_OUTSIDER = "outsider"


def _read_up_to(last):
    """A thread that yields `last` and fails any read past it."""
    yield last
    raise AssertionError("the thread was read past the notice")

# Every comment the ledger's bound holds, and ledgers one entry past it: one
# carrying an older comment beside them, and one carrying an id twice.
_NEWEST = tuple(range(1, comments._ORCH_COMMENT_ID_CAP + 1))

_PAST_THE_BOUND = MappingProxyType({
    "a comment past the bound": (0, *_NEWEST),
    "an id carried twice": (1, *_NEWEST),
})

# Records that add nothing to those ledgers: none at all, as a merge of a
# reading that brings nothing new, and an id they already hold re-recorded.
_ADDING_NOTHING = ((), (1,))


class OrchestratorCommentLedgerTest(unittest.TestCase):
    """One bounded id list and one marker cover both surfaces we post to."""

    def setUp(self) -> None:
        self.gh = FakeGitHubClient()
        self.issue = make_issue(_LEDGER_ISSUE_NUMBER)
        self.gh.add_issue(self.issue)
        self.state = PinnedState(state_data={})

    def test_a_report_enters_the_ledger_once(self) -> None:
        # A post whose response was lost hands back no id, so the retry that
        # finds the comment is where it is recorded -- once, however many
        # readings find it after -- and its body carries the marker the
        # user-content filters pass over.
        pull_request = FakePR(number=_LEDGER_PR_NUMBER)
        self.gh.add_pr(pull_request)
        report = make_developer_report(_LEDGER_PR_NUMBER)
        self.gh.report_failures.lost.add(_LEDGER_PR_NUMBER)
        with self.assertLogs("orchestrator.github", "WARNING"):
            lost = _report_publishing._publish_developer_report(
                self.gh, pull_request, self.state, report,
            )
        self.gh.report_failures.lost.clear()

        found = [
            _report_publishing._publish_developer_report(self.gh, pull_request, self.state, report)
            for _ in range(2)
        ]

        posted = pull_request.issue_comments[-1]
        self.assertIs(lost.presence, ReportPresence.UNCONFIRMED)
        self.assertEqual(
            [(reading.presence, reading.found) for reading in found],
            [(ReportPresence.PRESENT, posted), (ReportPresence.PRESENT, posted)],
        )
        self.assertEqual(self.state.get(_LEDGER_KEY), [posted.id])
        self.assertIn(comments._ORCH_COMMENT_MARKER, posted.body)

    def test_both_surfaces_land_in_one_id_list(self) -> None:
        # Issue and PR-conversation comments share the IssueComment id space,
        # so the scans that filter "ours" only ever consult this one list.
        issue_comment = comments._post_issue_comment(
            self.gh, self.issue, self.state, _ISSUE_BODY,
        )
        pr_comment = comments._post_pr_comment(
            self.gh, _LEDGER_PR_NUMBER, self.state, "rebased onto base",
        )

        posted_ids = [issue_comment.id, pr_comment.id]
        self.assertEqual(self.state.get(_LEDGER_KEY), posted_ids)
        self.assertEqual(comments._orchestrator_ids(self.state), set(posted_ids))

    def test_every_posted_body_carries_the_marker(self) -> None:
        # The marker is what identifies a bot comment once its id has aged out
        # of the list below, so it has to be on the body that actually shipped
        # -- appended to the caller's text, not in place of it.
        comments._post_issue_comment(self.gh, self.issue, self.state, _ISSUE_BODY)
        comments._post_pr_comment(self.gh, _LEDGER_PR_NUMBER, self.state, "rebased")

        marker = comments._ORCH_COMMENT_MARKER
        issue_body = self.gh.posted_comments[-1][1]
        self.assertIn(marker, issue_body)
        self.assertTrue(issue_body.startswith(_ISSUE_BODY))
        self.assertIn(marker, self.gh.posted_pr_comments[-1][1])

    def test_marker_is_idempotent_on_double_wrap(self) -> None:
        # A caller that passes a body already carrying the marker (a helper
        # chain forwarding a pre-built body) must not get a second copy.
        marked = comments._with_orch_marker("hi")

        twice = comments._with_orch_marker(marked)

        self.assertEqual(marked, twice)
        self.assertEqual(twice.count(comments._ORCH_COMMENT_MARKER), 1)


class OrchestratorCommentBoundTest(unittest.TestCase):
    """The ledger's bound keeps the newest comments, by id, however their ids arrive."""

    def setUp(self) -> None:
        self.state = PinnedState(state_data={})

    def test_ledger_evicts_the_oldest_ids_at_the_cap(self) -> None:
        # A long-lived issue would grow the pinned comment unboundedly without
        # this; the newest ids are the ones a fresh feedback scan can still see.
        cap = comments._ORCH_COMMENT_ID_CAP
        self.state.set(_LEDGER_KEY, list(range(cap)))

        comments._track_orchestrator_comment(self.state, cap)

        retained = list(range(1, cap + 1))
        self.assertEqual(self.state.get(_LEDGER_KEY), retained)

    def test_the_oldest_comment_goes_wherever_it_sits(self) -> None:
        # A report enters the ledger on whichever reading finds it, so an
        # older id can sit behind newer ones: GitHub ids ascend, and the
        # smallest is the comment to evict, not the first entry.
        cap = comments._ORCH_COMMENT_ID_CAP
        found_late = [*range(2, cap + 1), 1]
        self.state.set(_LEDGER_KEY, found_late)

        comments._track_orchestrator_comment(self.state, cap + 1)

        retained = list(range(2, cap + 2))
        self.assertEqual(self.state.get(_LEDGER_KEY), retained)

    def test_a_merge_at_the_cap_keeps_the_newest_ids(self) -> None:
        # A road merging another reading of a full ledger -- one taken before
        # its own post evicted the oldest id -- gets that id offered back: it
        # is evicted again rather than the next oldest in its place, and an
        # id the other reading added past it is kept, as the newest are.
        cap = comments._ORCH_COMMENT_ID_CAP
        read_before = list(range(cap))
        self.state.set(_LEDGER_KEY, read_before)
        comments._track_orchestrator_comment(self.state, cap)

        comments._track_orchestrator_comment(self.state, *read_before)
        unchanged = self.state.get(_LEDGER_KEY)
        comments._track_orchestrator_comment(self.state, *read_before, cap + 1)

        newest = list(range(2, cap + 2))
        self.assertEqual(unchanged, list(range(1, cap + 1)))
        self.assertEqual(self.state.get(_LEDGER_KEY), newest)

    def test_nothing_added_still_bounds_the_ledger(self) -> None:
        # A ledger past the bound -- an older binary's, a hand edit -- is cut
        # to the newest ids by the next record, even one that adds nothing. The
        # bound counts comments rather than entries, so one id carried twice is
        # an entry past it but no comment: every comment stays, each once,
        # where it first stands.
        for name, recorded in itertools.product(_PAST_THE_BOUND, _ADDING_NOTHING):
            with self.subTest(name, recorded=recorded):
                self.state.set(_LEDGER_KEY, list(_PAST_THE_BOUND[name]))

                comments._track_orchestrator_comment(self.state, *recorded)

                self.assertEqual(self.state.get(_LEDGER_KEY), list(_NEWEST))


class SaidUnderTest(unittest.TestCase):
    """A notice is already said where a comment of ours on the thread carries its marker."""

    def setUp(self) -> None:
        ours = FakeUser(DEFAULT_BOT_LOGIN)
        outsider = FakeUser(_OUTSIDER)
        self.pasted = FakeComment(id=1, body=f"copied {_SAID_MARKER}", user=outsider)
        self.said = FakeComment(id=2, body=f"the notice\n\n{_SAID_MARKER}", user=ours)
        again = FakeComment(id=3, body=f"said again {_SAID_MARKER}", user=ours)
        self.issue = make_issue(_SAID_ISSUE_NUMBER, comments=[self.pasted, self.said, again])

    def test_our_first_comment_is_the_notice(self) -> None:
        gh = FakeGitHubClient([self.issue])

        self.assertIs(comments.said_under(gh, self.issue, _SAID_MARKER), self.said)
        self.assertIsNone(comments.said_under(gh, self.issue, _UNSAID_MARKER))
        self.assertIsNone(
            comments.said_under(gh, self.issue, _SAID_MARKER, thread=[self.pasted]),
            "a reading the caller holds is searched in place of the thread, and a copy anybody pasted is no notice",
        )

    def test_no_login_reads_the_marker_alone(self) -> None:
        gh = FakeGitHubClient([self.issue], bot_login=None)

        self.assertIs(comments.said_under(gh, self.issue, _SAID_MARKER), self.pasted)

    def test_the_walk_stops_at_the_first_match(self) -> None:
        thread = _read_up_to(self.said)

        said = comments.said_under(FakeGitHubClient(), self.issue, _SAID_MARKER, thread=thread)

        self.assertIs(said, self.said)


class RecentCommentsTrustFilterTest(unittest.TestCase):
    """The thread read is where the allowlist stops an injected comment."""

    def test_outsider_dropped_allowed_kept(self) -> None:
        with patch.object(config, trust.ALLOWLIST_CONFIG, (trust.ALLOWED_AUTHOR,)):
            text = _prompt_context._recent_comments_text(trust.issue_with_comments())

        self.assertNotIn(trust.MALICIOUS_URL, text)
        self.assertNotIn(trust.PATCH_INSTRUCTION, text)
        self.assertIn(trust.ALLOWED_MARKER, text)

    def test_empty_allowlist_keeps_the_full_thread(self) -> None:
        # An empty allowlist trusts everyone, so the outsider's comment
        # still reaches the prompt.
        with patch.object(config, trust.ALLOWLIST_CONFIG, ()):
            text = _prompt_context._recent_comments_text(trust.issue_with_comments())

        self.assertIn(trust.MALICIOUS_URL, text)
        self.assertIn(trust.ALLOWED_MARKER, text)


class ThreadTextParagraphsTest(unittest.TestCase):
    """Quoted comments reach a prompt as separate paragraphs.

    The prompt builders assemble their own sections around this text with the
    same break, so a thread that ran together with the sections framing it
    would read to the agent as one undifferentiated block.
    """

    def test_kept_comments_are_joined_by_a_blank_line(self) -> None:
        issue = make_issue(
            _THREAD_ISSUE_NUMBER,
            comments=[
                FakeComment(1, "please rebase", FakeUser("alice")),
                FakeComment(2, "and squash", FakeUser("bob")),
            ],
        )

        with patch.object(config, trust.ALLOWLIST_CONFIG, ()):
            text = _prompt_context._recent_comments_text(issue)

        self.assertEqual(text, "@alice: please rebase\n\n@bob: and squash")


class QuoteCommentLineTest(unittest.TestCase):
    """`_quote_comment_line` is the shared `@author[label]: body` formatter the
    resume/followup prompt builders and the fresh-comment stage handlers fold
    each already-selected comment through."""

    def test_author_body_label_and_fallbacks(self) -> None:
        cases = (
            (FakeComment(1, "please rebase", FakeUser("alice")), "", "@alice: please rebase"),
            (FakeComment(2, "on the PR", FakeUser("bob")), " (PR comment)",
             "@bob (PR comment): on the PR"),
            (FakeComment(3, "no account", None), "", "@user: no account"),
            (FakeComment(4, None, FakeUser("carol")), "", "@carol: "),
        )
        for comment, label, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(
                    _prompt_context._quote_comment_line(comment, label), expected,
                )


if __name__ == "__main__":
    unittest.main()
