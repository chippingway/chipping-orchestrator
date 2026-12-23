# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Public surface and owner identity for the scheduler package."""

from __future__ import annotations

import unittest

from orchestrator import scheduler as _scheduler
from orchestrator.scheduler import models as _models, service as _service

# Owner-only names the facade must not resolve: the normalized submission and
# the function that builds it belong to `models`, the composition layers and the
# exempt pool size to `service`. Code that needs one imports its owner directly.
_OWNER_ONLY_NAMES = (
    "Submission",
    "normalize_submission",
    "_SchedulerViewMixin",
    "_SchedulerReservationMixin",
    "_SchedulerExecutionMixin",
    "_EXEMPT_POOL_WORKERS",
)


class PublicSurfaceTest(unittest.TestCase):
    """The facade publishes a narrow `__all__` backed by owner identities."""

    def test_all_names_the_narrow_public_surface(self) -> None:
        self.assertEqual(
            _scheduler.__all__,
            (
                "IssueScheduler",
                "SubmissionRequest",
            ),
        )

    def test_public_names_are_owner_re_exports(self) -> None:
        # Each public name resolves to the owning module's object rather than a
        # rebuilt copy, so a caller reaching through the facade sees the owner's
        # definition.
        self.assertIs(_scheduler.IssueScheduler, _service.IssueScheduler)
        self.assertIs(_scheduler.SubmissionRequest, _models.SubmissionRequest)

    def test_facade_hides_owner_only_names(self) -> None:
        for owner_only_name in _OWNER_ONLY_NAMES:
            with self.subTest(name=owner_only_name), self.assertRaises(AttributeError):
                getattr(_scheduler, owner_only_name)


if __name__ == "__main__":
    unittest.main()
