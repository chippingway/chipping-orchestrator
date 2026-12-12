# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A patch on an owner a reviewer round calls reaches that call.

The round reads the owners it borrows from through their module aliases, so a
test patching the defining module -- the provider stops a returned run is asked
about, the continue its launch spends, and the disposition of its verdict --
intercepts the call the round makes.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator.workflow.stages.validating import provider_stops, review_disposition
from tests.workflow.stages.validating import validating_review_test_support as support

# `(owner, name)`: what an approving reviewer round calls on each owner.
_CALLED = (
    (provider_stops, "spends_the_continue"),
    (provider_stops, "parks_a_provider_stop"),
    (review_disposition, "disposes_of_the_verdict"),
)


class OwnerPatchTest(unittest.TestCase, support.FreshReviewFixtureMixin):
    """Each owner the reviewer round calls is patched where it is defined, and the patch is what runs."""

    def test_a_patched_owner_is_called(self) -> None:
        for owner, name in _CALLED:
            with self.subTest(name=name), patch.object(owner, name) as patched:
                self._approves()
                patched.assert_called_once()

    def _approves(self) -> None:
        """One validating tick whose reviewer approves the seeded pull request."""
        github, issue = self._seeded()
        approval = support._agent(last_message=support.REVIEW_APPROVED_MESSAGE)
        self._run_validating(github, issue, run_agent=approval, head_shas=(support.BEFORE_FIX_SHA,))


if __name__ == "__main__":
    unittest.main()
