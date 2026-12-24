# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The delivery-receipt owner: the spelling a receipt is minted in, and the comments of ours that carry one.

The spelling is a current format -- live pinned records and comments carry
receipts minted in it -- so it is pinned here literally.
"""
from __future__ import annotations

import unittest

from orchestrator.workflow.engine import delivery_receipts
from tests.support.fakes import DEFAULT_BOT_LOGIN, FakeComment, FakeGitHubClient, FakeUser

_SPELLED = r"\A[0-9a-f]{16}\Z"

# A recorded receipt of every shape a hand edit could leave, none of them the minted one.
_MISSHAPEN = (
    "0123456789ABCDEF",
    "0123456789abcde",
    "0123456789abcdef0",
    " 0123456789abcdef",
    "",
    None,
    1234567890123456,
    ["0123456789abcdef"],
)

_SENTENCE = ":robot: the notice"


class ReceiptSpellingTest(unittest.TestCase):
    """A receipt is minted as sixteen lowercase hex digits, and only that spelling names one."""

    def test_a_minted_receipt_is_well_formed(self) -> None:
        minted = [delivery_receipts.mint() for _ in range(2)]

        for receipt in minted:
            self.assertRegex(receipt, _SPELLED)
            self.assertTrue(delivery_receipts.well_formed(receipt))
        self.assertNotEqual(*minted)

    def test_any_other_shape_is_not(self) -> None:
        for recorded in _MISSHAPEN:
            with self.subTest(recorded=recorded):
                self.assertFalse(delivery_receipts.well_formed(recorded))


class CarryingTest(unittest.TestCase):
    """The comments of ours on a reading that carry a receipt, in reading order."""

    def test_only_ours_are_answered(self) -> None:
        ours = FakeUser(DEFAULT_BOT_LOGIN)
        thread = [
            FakeComment(id=5, body=_SENTENCE, user=ours),
            FakeComment(id=6, body=_SENTENCE, user=FakeUser("outsider")),
            FakeComment(id=7, body=f"{_SENTENCE}, said again", user=ours),
            FakeComment(id=8, body="something else", user=ours),
        ]

        carrying = delivery_receipts.carrying(FakeGitHubClient(), thread, _SENTENCE)

        self.assertEqual([posted.id for posted in carrying], [5, 7])
