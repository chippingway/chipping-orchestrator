# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The direction the developer session's imports run in."""

from __future__ import annotations

import unittest
from pathlib import Path

from orchestrator.workflow import dev_session as _dev_session
from tests.repository.import_test_support import every_import, names_any

_STAGE_TREE = "orchestrator.workflow.stages"


class StageDirectionTest(unittest.TestCase):
    """Every stage that launches a developer imports the package, so it imports none of them.

    Read off the source at every scope: an import deferred into a call leaves
    the package as unable to stand without that stage as one at module scope.
    """

    def test_no_owner_names_a_stage(self) -> None:
        sources = sorted(Path(_dev_session.__file__).parent.rglob("*.py"))
        self.assertGreater(len(sources), 1, msg="read no owner of the package")
        for source in sources:
            with self.subTest(owner=source.stem):
                staged = [target for target in every_import(source) if names_any(target, (_STAGE_TREE,))]
                self.assertEqual(sorted(staged), [])
