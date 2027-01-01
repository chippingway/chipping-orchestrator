# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""An adjudicated commit nobody authorized, on the side that already published.

An exemption with no authorization beside it lets nothing past the size gate
on its own, and what that costs on a pull request the remote already carries is
not what it costs before one exists. A commit the pull request is standing on has
already been delivered: the push would move nothing, so what is left is the
bookkeeping behind it, and holding that back would strand published work under
a stage no later tick advances. A commit it is NOT standing on is an
unmeasured push waiting to happen, and it is measured and held like any other.
"""

from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator import config
from tests.support import fakes
from tests.workflow import fixtures
from tests.workflow.stages.fixing import (
    fixing_test_support as fixing,
    published_gate_support as support,
)

_KEY_OVERRIDE_CANDIDATE_SHA = "late_override_candidate_sha"

# The two comments a human writes past the park's own notice: prose, and the
# authorization after it. Ordered, because which of them is the LAST word is
# what a standing park is answered by.
_PROSE_COMMENT = 7300
_AUTHORIZING_COMMENT = 7301

PARK_UNAUTHORIZED_EXEMPTION = "late_unauthorized_exemption"

# The half of the park notice that differs by the side of publication it was
# taken on: the offer this seam may not make, and what it says instead.
_RESUMED_AGAINST_IT = "the developer is resumed against it"
_REACHES_NO_AGENT = "prose here reaches no agent"


class DeliveredExemptionTest(unittest.TestCase, support._SizeGateFixtureMixin):
    """A commit its own pull request already carries finishes its bookkeeping."""

    def setUp(self) -> None:
        self.scenario = self._seed_fix_round(
            pr_head=fixtures.MEASURED_CANDIDATE_SHA,
            **{
                **fixtures._bare_exemption(),
                # The debt the settlement recorded beside the exemption, which is
                # also what tells the remote standing on the accepted commit from
                # somebody else's push landing there.
                support.KEY_APPROVED_SHA: fixtures.MEASURED_CANDIDATE_SHA,
            },
        )
        with patch.object(config, support.MAX_ADDED_LINES, support.CEILING):
            self.mocks = self._run_fix_round(
                self.scenario, added_lines=support.PAST_THE_CEILING,
            )

    def test_it_publishes_without_a_reading(self) -> None:
        # Nothing is being decided about whether unmeasured bulk may reach a
        # pull request -- it is there. Measuring it would only stop the
        # relabel behind a publication that has already happened.
        self._assert_unmeasured(self.mocks)
        self._assert_settled_publication(self.mocks)

    def test_it_hands_the_issue_on(self) -> None:
        self.assertIn((fixing.ISSUE, fixtures.LABEL_VALIDATING), self.scenario.github.label_history)


class UndeliveredExemptionTest(unittest.TestCase, support._SizeGateFixtureMixin):
    """The same record where the push has not happened is measured and held."""

    def setUp(self) -> None:
        self.scenario = self._seed_fix_round(**{
            **fixtures._bare_exemption(),
            support.KEY_APPROVED_SHA: fixtures.MEASURED_CANDIDATE_SHA,
        })
        with patch.object(config, support.MAX_ADDED_LINES, support.CEILING):
            self.mocks = self._run_fix_round(
                self.scenario, added_lines=support.PAST_THE_CEILING,
            )

    def test_the_debt_does_not_publish_it(self) -> None:
        # The approval is the settlement's own publication debt rather than a
        # reading this gate took, so it is worth exactly what the exemption
        # beside it is worth.
        self._assert_unpushed(self.mocks)
        self.assertEqual(
            self.mocks[support.COUNT_ADDED_LINES].call_count, 1,
        )

    def test_it_waits_for_the_authorization(self) -> None:
        # Parked rather than routed to the adjudication: the change has been
        # ruled one change, and what is missing is the human.
        pinned = self._pinned(self.scenario)

        self.assertTrue(pinned[fixtures.KEY_AWAITING_HUMAN])
        self.assertEqual(
            pinned[fixtures.KEY_PARK_REASON], PARK_UNAUTHORIZED_EXEMPTION,
        )
        self.assertEqual(self.scenario.github.label_history, [])


class _ParkedFixRound(support._SizeGateFixtureMixin):
    """One fix round already parked for an operator's authorization.

    Nothing on these stages goes back for a parked candidate except the debt
    reconciliation the dispatcher runs ahead of every handler, so the seed is
    the debt: an approval and the head it was pinned to, beside the exemption
    nothing authorizes.
    """

    def setUp(self) -> None:
        self.scenario = self._seed_fix_round(**{
            **fixtures._bare_exemption(),
            support.KEY_APPROVED_SHA: fixtures.MEASURED_CANDIDATE_SHA,
            # The head that approval was pinned to, which is what makes the debt one
            # the reconciliation ahead of every handler goes back for -- the only
            # road a parked issue on these stages has back to the gate.
            support.KEY_APPROVED_LEASE: fixtures.DEFAULT_PR_HEAD_SHA,
        })
        self.mocks = self._measured(added_lines=support.PAST_THE_CEILING)

    def _said_last(self) -> str:
        """What this issue's thread was told most recently."""
        posted = self.scenario.github.posted_comments
        return posted[-1][1]

    def _authorize(self) -> None:
        """One trusted whole-comment authorization past the park's notice."""
        self._said(
            fixtures._authorize_command(fixtures.MEASURED_CANDIDATE_SHA),
            comment_id=_AUTHORIZING_COMMENT,
        )

    def _said(self, body: str, comment_id: int = _PROSE_COMMENT) -> None:
        """One trusted human reply past the park's own notice."""
        self.scenario.issue.comments.append(fakes.FakeComment(
            id=comment_id, body=body, user=fakes.FakeUser(fixing.ALICE),
        ))

    def _measured(self, **run_options):
        """One whole poll of this issue under the fixture's own ceiling."""
        return self._polled(**run_options)[1]

    def _polled(self, **run_options):
        """That poll, reported with whether the stage handler was reached."""
        with patch.object(config, support.MAX_ADDED_LINES, support.CEILING):
            return self._poll(self.scenario, **run_options)


class ParkedAcrossPollsTest(_ParkedFixRound, unittest.TestCase):
    """The poll behind that park, and the command that reaches the gate."""

    def test_the_poll_behind_it_leaves_the_label(self) -> None:
        # A record answering "oversized" is what this workflow means by an
        # adjudication in flight: the dispatcher puts `workflow:decomposing`
        # back over one before any stage sees the issue, and the park would be
        # gone by the time anything could answer it. So the count the park
        # took is deliberately not durable, and this is where that bites.
        self._measured(added_lines=support.PAST_THE_CEILING)

        self.assertEqual(self.scenario.github.label_history, [])
        self.assertEqual(
            self._pinned(self.scenario)[fixtures.KEY_PARK_REASON],
            PARK_UNAUTHORIZED_EXEMPTION,
        )

    def test_a_later_command_publishes(self) -> None:
        # The command reaches the gate on the road the debt reconciliation
        # opens, which is the only one these stages have while the park
        # stands. What it earns is the record and the push in one poll.
        self._authorize()

        mocks = self._measured(added_lines=support.PAST_THE_CEILING)

        self._assert_pushed_once(mocks)
        pinned = self._pinned(self.scenario)
        self.assertEqual(
            pinned[_KEY_OVERRIDE_CANDIDATE_SHA], fixtures.MEASURED_CANDIDATE_SHA,
        )
        self.assertFalse(pinned[fixtures.KEY_AWAITING_HUMAN])


class ParkedProseTest(_ParkedFixRound, unittest.TestCase):
    """What a reply that is not the command is worth on this side.

    Nothing, and the notice says so rather than promising otherwise: the debt
    reconciliation owns the tick ahead of the stage handler while the
    candidate is unmeasured and unpushed, so no road here carries a human's
    words to an agent.
    """

    def test_the_notice_promises_no_resume(self) -> None:
        # A notice offering a resume would have somebody writing into a thread
        # nothing reads.
        said = self._said_last()

        self.assertIn(fixtures._authorize_command(fixtures.MEASURED_CANDIDATE_SHA), said)
        self.assertNotIn(_RESUMED_AGAINST_IT, said)
        self.assertIn(_REACHES_NO_AGENT, said)

    def test_prose_holds_the_park_and_runs_nothing(self) -> None:
        # What the notice above promises, pinned: guidance on this seam is not
        # carried anywhere. The debt reconciliation owns the tick ahead of the
        # stage handler while the candidate is unmeasured and unpushed, so the
        # park simply stands -- and the command posted after it is still the
        # last word, which is what keeps the prose from poisoning the park.
        self._said("please reduce this change instead")

        handled, _ = self._polled(added_lines=support.PAST_THE_CEILING)

        self.assertFalse(handled)
        self.assertEqual(
            self._pinned(self.scenario)[fixtures.KEY_PARK_REASON],
            PARK_UNAUTHORIZED_EXEMPTION,
        )
        self._authorize()
        self._assert_pushed_once(self._measured(added_lines=support.PAST_THE_CEILING))
