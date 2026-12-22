# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a traceback says: an error pytest gives on a summary line or a line traceback opens on its exception."""
from __future__ import annotations

import unittest

from orchestrator.workflow.engine.review_findings_pytest_shapes import says

_SINGLE_GROUP = "ValueError('inner') [single exception in ExceptionGroup]"


class ExceptionTextTest(unittest.TestCase):
    """An error pytest gives opens on the exception a traceback shows."""

    def test_errors_open_on_shown_exceptions(self) -> None:
        # An error pytest gives opens on a traceback's exception: an assertion
        # without the name Python's own form keeps, and a group holding one
        # exception by that exception's repr and the group's own name -- which
        # a `--tb=line` section holds as given.
        said = (
            ("AssertionError: assert 0 == 1", "assert 0 == 1", True),
            ("ExceptionGroup: group (1 sub-exception)", _SINGLE_GROUP, True),
            (_SINGLE_GROUP, _SINGLE_GROUP, True),
            ("ValueError('other') [single exception in ExceptionGroup]", _SINGLE_GROUP, False),
            ("ExceptionGroup: group (2 sub-exceptions)", _SINGLE_GROUP, False),
            ("BaseExceptionGroup: group (1 sub-exception)", _SINGLE_GROUP, False),
            ("ValueError: empty", "", False),
        )
        for raised, shown, opens in said:
            with self.subTest(raised=raised, shown=shown):
                self.assertIs(says(raised, shown), opens)


if __name__ == "__main__":
    unittest.main()
