# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Terminal answers a verified crash recovery selects on the `outcomes` owner."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from orchestrator.workflow.auto_rebase import outcomes
from tests.git.base_sync.sync_test_support import _git_result, _patch_base_sync
from tests.workflow.auto_rebase import base_sync_helpers as fixtures
from tests.workflow.auto_rebase.park_assertions import _rolled_back_notice

SHORT_LOCAL = fixtures.RECOVERED_SHA[:8]

SHORT_REMOTE = fixtures.REMOTE_SHA[:8]

DIRTY_FILES = ("scratch.txt", "notes.md")


def _park_dirty(context, snapshot) -> bool:
    """Park a dirty recovery over a fixed set of leftover files."""
    return outcomes._park_dirty_recovery(context, snapshot, list(DIRTY_FILES))


# Each park outcome, the durable reason it records, the clean it runs behind its
# reset, and the phrases that tell its HITL message apart from the others.
PARK_CASES = (
    (
        outcomes._reject_unknown_recovery_comparison,
        fixtures.PARK_PUSH_FAILED,
        (),
        (SHORT_LOCAL, SHORT_REMOTE, "`(0, 0)`"),
    ),
    (
        outcomes._park_diverged_recovery,
        fixtures.PARK_PUSH_FAILED,
        (),
        (SHORT_LOCAL, "1 ahead and 1 behind", "updated out-of-band"),
    ),
    (
        _park_dirty,
        fixtures.PARK_DIRTY,
        (("clean", "-fd"),),
        (SHORT_LOCAL, f"carries {len(DIRTY_FILES)} uncommitted change(s)"),
    ),
    (
        outcomes._park_failed_recovery_push,
        fixtures.PARK_PUSH_FAILED,
        (),
        (SHORT_LOCAL, "`--force-with-lease` push"),
    ),
)


class RecoveryParkTest(unittest.TestCase):
    """Every unfinishable recovery resets onto the anchor and parks."""

    def test_each_park_names_its_reason(self) -> None:
        for park, reason, cleans, told in PARK_CASES:
            with self.subTest(park=park.__name__):
                self._assert_parks(park, reason, cleans, told)

    def _assert_parks(self, park, reason: str, cleans: tuple, told: tuple) -> None:
        """`park` rolls an anchored attempt back and parks it, its notice saying each of `told`."""
        context = fixtures._recovery_context(
            pending_auto_base_rebase_push_sha=fixtures.PRE_REBASE_SHA,
        )
        hardened = MagicMock(return_value=_git_result())

        # Every park owns the tick: the caller stops here rather than falling
        # through to the normal rebase flow against a parked issue.
        with _patch_base_sync(hardened=hardened):
            self.assertTrue(park(context, fixtures._snapshot(ahead=1, behind=1)))

        notice = _rolled_back_notice(self, context, hardened, reason=reason, cleans=cleans)
        for phrase in told:
            self.assertIn(phrase, notice)
