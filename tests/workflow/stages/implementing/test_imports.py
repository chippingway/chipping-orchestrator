# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Layering and dispatch-target checks for the stage package."""

from __future__ import annotations

import importlib
import unittest
from pathlib import Path
from types import MappingProxyType

from orchestrator.workflow.engine import pickup as _pickup, stage_targets as _stage_targets
from orchestrator.workflow.state import WorkflowLabel
from tests.support.import_probes import probe_import
from tests.support.package_owners import package_owners

_PACKAGE = "orchestrator.workflow.stages.implementing"

_PARENT = "orchestrator.workflow.stages"

_HANDLER_OWNER = "handler"

# Every owner, read off the directory and bound at module scope, so collecting
# this file is what plants each in `sys.modules` -- the same protection each
# sibling owner package gets from its own import test, and what keeps an owner
# from being first imported by a test that has already reloaded the modules it
# binds.
_OWNER_MODULES = MappingProxyType({
    owner: importlib.import_module(f"{_PACKAGE}.{owner}")
    for owner in package_owners(_PACKAGE)
})

_HANDLE_IMPLEMENTING = "_handle_implementing"


class LayeringTest(unittest.TestCase):
    """The initializer costs the package above it and nothing else."""

    def test_initializer_reaches_no_owner(self) -> None:
        # An eager owner binding here would charge a park or a session read for
        # the publication path it never reaches -- and for the worktree, GitHub,
        # and analytics subsystems those sit on.
        self.assertEqual(
            probe_import(_PACKAGE).orchestrator_modules,
            probe_import(_PARENT).orchestrator_modules | {_PACKAGE},
        )


class DispatchTargetTest(unittest.TestCase):
    """The dispatcher and the pickup start name the handler owner."""

    def test_label_resolves_to_the_handler_owner(self) -> None:
        # A dispatched handler is resolved off the module the table names, so
        # that is where a patch has to land to intercept one.
        owner = _OWNER_MODULES[_HANDLER_OWNER]
        self.assertEqual(
            _stage_targets._STAGE_HANDLER_TARGETS[WorkflowLabel.IMPLEMENTING],
            (owner.__name__, _HANDLE_IMPLEMENTING),
        )
        self.assertTrue(hasattr(owner, _HANDLE_IMPLEMENTING))

    def test_decompose_off_start_names_the_owner(self) -> None:
        # `DECOMPOSE=off` dispatches the handler inside the pickup tick, so the
        # legacy start reads it off the owner for the same reason.
        source = Path(_pickup.__file__).read_text(encoding="utf-8")
        self.assertIn(
            f"from {_PACKAGE}.{_HANDLER_OWNER} import {_HANDLE_IMPLEMENTING}", source,
        )


if __name__ == "__main__":
    unittest.main()
