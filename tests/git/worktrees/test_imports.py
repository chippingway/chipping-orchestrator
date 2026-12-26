# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Logger-channel checks for the worktrees owners."""

from __future__ import annotations

import logging
import unittest
from importlib import import_module

from tests.support.package_owners import package_owners

_PACKAGE = "orchestrator.git.worktrees"

# The channel the owners report on. It is a name rather than a module path, so
# nothing resolves at the spelling it reads like.
_LIFECYCLE_SPELLING = "orchestrator.worktree_lifecycle"


def _bound_loggers(owner: str) -> tuple[tuple[str, logging.Logger], ...]:
    """Every logger the owner binds at module scope, under whatever name."""
    module = import_module(f"{_PACKAGE}.{owner}")
    return tuple(
        (name, bound)
        for name, bound in module.__dict__.items()
        if isinstance(bound, logging.Logger)
    )


class ReportingChannelTest(unittest.TestCase):
    """Every owner that logs reports on the operator-facing channel.

    Operators filter on the rendered prefix and attach handlers to it, so a
    logger renamed after its own module path would silently drop that
    owner's worktree and branch teardown lines out of their filters.
    """

    def test_owners_keep_the_operator_name(self) -> None:
        # Every owner on disk is asked, and every logger it binds whatever the
        # binding is called, so a new owner that reports -- or an existing one
        # that rebinds its logger under another name -- is held to the channel.
        for owner in package_owners(_PACKAGE):
            for name, logger in _bound_loggers(owner):
                with self.subTest(owner=owner, name=name):
                    self.assertEqual(logger.name, _LIFECYCLE_SPELLING)


if __name__ == "__main__":
    unittest.main()
