# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Relabelled replay attempts clear only evidence that strands nothing."""
from __future__ import annotations

from dataclasses import replace
from unittest.mock import MagicMock, patch

from orchestrator.git.verification import probes as _verification_probes
from orchestrator.workflow.auto_rebase import replay_cleanup as _replay_cleanup, snapshot
from orchestrator.workflow.late_split import rewrites as _rewrites, state as _late_state
from tests.git.base_sync import base_sync_helpers as fixtures
from tests.workflow.auto_rebase import (
    recovery_transfer_test_support as _recovery_cases,
    transfers_test_support as seed,
)
from tests.workflow.stages.decomposition.late_relabel_support import NOT_LIVE_GENERATIONS, OWED_READ_GENERATION

# What the stranded park asks for over each generation beside the anchor: the
# label back, save under a live adjudication, whose own guard would undo that.
_ASKED_OVER = (
    ("live", OWED_READ_GENERATION, "Relabelling does not help"),
    *(
        (described, generation, "Put the issue back on the stage")
        for described, generation in NOT_LIVE_GENERATIONS
    ),
)


class _RelabelledCase(seed.TransferCase):
    """An interrupted attempt whose issue was moved off the stages the refresh drives."""

    def setUp(self) -> None:
        super().setUp()
        # The terms an attempt pins with its anchor, and nothing past them:
        # an attempt that never got as far as git.
        self._fresh(pending_rewrite=seed.DECLARED)
        self.state.set(_recovery_cases.ANCHOR_KEY, seed.ACCEPTED_SHA)

    def _assert_stranded(self, head: str) -> None:
        """The anchor and the park both stand, and nothing was cleared."""
        self._answers(head).assert_not_called()

        pinned = self.context.gh.pinned_data(fixtures.ISSUE)
        self.assertEqual(pinned[_recovery_cases.ANCHOR_KEY], seed.ACCEPTED_SHA)
        self.assertTrue(pinned[fixtures.KEY_AWAITING_HUMAN])
        self.assertEqual(
            pinned[fixtures.KEY_PARK_REASON], "auto_base_rebase_failed",
        )

    def _answers(self, head: str) -> MagicMock:
        """Answer the relabelled anchor over `head`, handing back the clear."""
        cleared = _recovery_cases._handled()
        with patch.object(
            snapshot, "_clear_ineligible_recovery", cleared,
        ), patch.object(
            _verification_probes, "_head_sha", MagicMock(return_value=head),
        ):
            self.assertTrue(_replay_cleanup._answers_an_ineligible_label(
                replace(self.context, label=_recovery_cases._RESOLVING),
            ))
        return cleared


class IneligibleLabelTest(_RelabelledCase):
    """A relabel off the refreshed stages clears only what strands nothing.

    Nothing under such a label comes back to fetch or compare, so the anchor
    is either dropped or parked over -- and dropped over anything the attempt
    left, that record is stranded with nothing naming what the branch would go
    back to.
    """

    def test_an_untouched_anchor_is_cleared(self) -> None:
        self._answers(seed.ACCEPTED_SHA).assert_called_once()

        self.assertFalse(self.state.get(fixtures.KEY_AWAITING_HUMAN))

    def test_a_rotation_moved_past_is_cleared(self) -> None:
        # A settled rotation is never cleared, so once a later adjudication
        # accepts fresh work it describes a commit nothing exempts. Read as a
        # push still owed, every untouched attempt this issue makes would park
        # under a relabel with nothing it did left to release it.
        seed.settled(self.state)
        _rewrites.forget_transfer_proof(self.state)
        seed.adjudicated(self.state, accepted=seed.NEWER_SHA)
        self.state.set(_recovery_cases.ANCHOR_KEY, seed.NEWER_SHA)
        self.context = replace(
            self.context, pending_pre_rebase_sha=seed.NEWER_SHA,
        )

        self._answers(seed.NEWER_SHA).assert_called_once()

        self.assertFalse(self.state.get(fixtures.KEY_AWAITING_HUMAN))


    def test_every_leftover_is_kept(self) -> None:
        for described, recorded, granted, announced, head in (
            ("a recorded replay", seed.RECORDED, False, "", seed.ACCEPTED_SHA),
            ("a damaged record", seed.DAMAGED, False, "", seed.ACCEPTED_SHA),
            ("an announcement", seed.DECLARED, False, seed.REPLAYED_SHA, seed.ACCEPTED_SHA),
            ("an unspent permission", seed.DECLARED, True, "", seed.ACCEPTED_SHA),
            ("a moved checkout", seed.DECLARED, False, "", seed.REPLAYED_SHA),
            # No attempt leaves its anchor without the terms, so a clear would
            # discard a record nothing can account for.
            ("an anchor with no terms", seed.ABSENT, False, "", seed.ACCEPTED_SHA),
        ):
            with self.subTest(described):
                self._fresh(pending_rewrite=recorded)
                self.state.set(_recovery_cases.ANCHOR_KEY, seed.ACCEPTED_SHA)
                if granted:
                    seed.granted(self.state)
                if announced:
                    _recovery_cases._announced(self.context, announced)

                self._assert_stranded(head)

    def test_the_stranded_park_is_taken_once(self) -> None:
        # Every poll under the wrong label comes back to the same comment, and
        # a park said again would ratchet the watermark past the reply that
        # releases it.
        self.context = replace(self.context, pending_rewrite=seed.RECORDED)

        self._answers(seed.ACCEPTED_SHA)
        self._answers(seed.ACCEPTED_SHA)

        self.assertEqual(len(self.context.gh.posted_comments), 1)


class AdjudicatedLabelTest(_RelabelledCase):
    """A stranded attempt's notice asks for what its issue's label holder will let stand."""

    def test_a_live_adjudication_keeps_its_label(self) -> None:
        for described, generation, asked in _ASKED_OVER:
            with self.subTest(described):
                self.assertIn(asked, self._notice_over(generation))

    def _notice_over(self, generation) -> str:
        """The one notice a stranded attempt leaves over `generation`."""
        self._fresh(pending_rewrite=seed.RECORDED)
        self.state.set(_recovery_cases.ANCHOR_KEY, seed.ACCEPTED_SHA)
        _late_state.write_late_generation(self.state, generation)

        self._assert_stranded(seed.ACCEPTED_SHA)

        notices = [notice for _issue, notice in self.context.gh.posted_comments]
        self.assertEqual(len(notices), 1)
        return notices[0]
