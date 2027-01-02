# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Where the default ceiling falls for a branch that moved a large package.

Both roads a committed candidate is published by, over real commits and git's
own count: the push that opens the pull request, and the fix pushed onto one
that already carries the move. The package alone is longer than the ceiling, so
a branch reaches these boundaries only where its moved files count by their
edits -- on the pull request's whole diff, the move it already carries included.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator import config
from orchestrator.git.measurement import additions as _additions
from orchestrator.git.measurement.models import FrozenCommit
from tests.workflow import fixtures
from tests.workflow.stages.fixing import (
    fixing_test_support as _fixing,
    published_gate_support as _published,
)
from tests.workflow.stages.implementing import late_gate_test_support as _gate
from tests.workflow.stages.moved_package_checkout import MovedPackageCheckout

_DEFAULT_CEILING = 4000


def _readings(checkout: MovedPackageCheckout) -> dict:
    """The gate's reads of this checkout: its own pair, and git's count over it."""
    return {
        "issue_worktree": checkout.worktree,
        "frozen_base": FrozenCommit(sha=checkout.base),
        "candidate_commit": FrozenCommit(sha=checkout.candidate),
        "added_lines": _additions._count_added_lines,
    }


class FirstPublicationTest(_gate._GateCase, unittest.TestCase):
    """The push that opens the pull request."""

    def test_exactly_the_ceiling_publishes(self) -> None:
        mocks = self._publish(_DEFAULT_CEILING)

        self._assert_published(mocks)
        self._assert_measured_at(_DEFAULT_CEILING)
        self.assertIn(
            (self.issue.number, fixtures.LABEL_VALIDATING), self.github.label_history,
        )

    def test_one_line_past_it_is_held(self) -> None:
        mocks = self._publish(_DEFAULT_CEILING + 1)

        self._assert_held(mocks)
        self._assert_measured_at(_DEFAULT_CEILING + 1)
        self.assertIn(
            (self.issue.number, fixtures.LABEL_DECOMPOSING), self.github.label_history,
        )

    def _publish(self, added_lines: int):
        """One implementing tick over a branch that adds this many lines."""
        checkout = MovedPackageCheckout(added_lines)
        checkout.prepare(self)
        with patch.object(config, "MAX_ADDED_LINES", _DEFAULT_CEILING):
            return self._run_gate(worktree=checkout.worktree, **_readings(checkout))

    def _assert_measured_at(self, added_lines: int) -> None:
        """The one reading this tick took came back with this count."""
        measured = self._records(_gate.EVENT_LATE_MEASUREMENT)
        self.assertEqual([record["additions"] for record in measured], [added_lines])


class OpenPullRequestTest(unittest.TestCase, _published._SizeGateFixtureMixin):
    """The fix pushed onto a pull request that already carries the move."""

    def test_exactly_the_ceiling_is_pushed(self) -> None:
        scenario, mocks = self._push_a_fix(_DEFAULT_CEILING)

        self._assert_pushed_once(mocks)
        self.assertEqual(
            scenario.github.label_history, [(_fixing.ISSUE, fixtures.LABEL_VALIDATING)],
        )

    def test_one_line_past_it_is_held(self) -> None:
        scenario, mocks = self._push_a_fix(_DEFAULT_CEILING + 1)

        self._assert_held(scenario, mocks)
        self.assertEqual(
            scenario.github.label_history, [(_fixing.ISSUE, fixtures.LABEL_DECOMPOSING)],
        )
        self.assertEqual(
            self._pinned(scenario)[_published.KEY_ADDITIONS], _DEFAULT_CEILING + 1,
        )

    def _push_a_fix(self, added_lines: int):
        """One fixing tick whose commit takes the pull request to this many lines."""
        checkout = MovedPackageCheckout(added_lines)
        checkout.prepare(self)
        scenario = self._seed_fix_round(pr_head=checkout.moved)
        with patch.object(config, "MAX_ADDED_LINES", _DEFAULT_CEILING):
            mocks = self._run_fix_round(
                scenario,
                head_shas=(checkout.moved, checkout.candidate),
                **_readings(checkout),
            )
        return scenario, mocks
