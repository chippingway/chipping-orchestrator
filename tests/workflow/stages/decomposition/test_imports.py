# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Layering and dispatch-target checks for the stage package."""

from __future__ import annotations

import importlib
import unittest
from types import MappingProxyType

from orchestrator.workflow.engine import stage_targets as _stage_targets
from orchestrator.workflow.state import WorkflowLabel
from tests.support.import_probes import probe_import
from tests.support.package_owners import package_owners

_PACKAGE = "orchestrator.workflow.stages.decomposition"

_PARENT = "orchestrator.workflow.stages"

_BLOCKED = "blocked"

# Every owner, read off the directory and bound at module scope, so collecting
# this file is what plants each in `sys.modules` -- the same protection each
# sibling owner package gets from its own import test, and what keeps an owner
# from being first imported by a test that has already reloaded the modules it
# binds.
_OWNER_MODULES = MappingProxyType({
    owner: importlib.import_module(f"{_PACKAGE}.{owner}")
    for owner in package_owners(_PACKAGE)
})

# The label -> owner pairs the dispatcher routes a decomposed issue through.
_DISPATCHED_HANDLERS = (
    (WorkflowLabel.DECOMPOSING, "run", "_handle_decomposing"),
    (WorkflowLabel.READY, _BLOCKED, "_handle_ready"),
    (WorkflowLabel.BLOCKED, _BLOCKED, "_handle_blocked"),
    (WorkflowLabel.UMBRELLA, "umbrella", "_handle_umbrella"),
)


class LayeringTest(unittest.TestCase):
    """The initializer costs the package above it and nothing else."""

    def test_initializer_reaches_no_owner(self) -> None:
        # An eager owner binding here would charge the `blocked` walk for the
        # manifest parser and the split writer it never reaches -- and for the
        # worktree, GitHub, and analytics subsystems those sit on.
        self.assertEqual(
            probe_import(_PACKAGE).orchestrator_modules,
            probe_import(_PARENT).orchestrator_modules | {_PACKAGE},
        )


class DispatchTargetTest(unittest.TestCase):
    """The dispatcher names the owner each handler lives on."""

    def test_the_cleanup_route_names_its_owner(self) -> None:
        # The one handler no label chooses. It is deliberately absent from the
        # table above -- an entry there would make it the handler for
        # `decomposing` and `umbrella` open or closed -- so nothing else pins
        # the pair, and a module renamed out from under it would surface as a
        # closed owner nothing ever settles.
        owner_name, handler_name = _stage_targets._CLEANUP_SWEEP_TARGET
        owner = _OWNER_MODULES["late_sweep"]

        self.assertEqual(owner_name, owner.__name__)
        self.assertTrue(callable(getattr(owner, handler_name)))
        self.assertNotIn(
            _stage_targets._CLEANUP_SWEEP_TARGET,
            _stage_targets._STAGE_HANDLER_TARGETS.values(),
        )

    def test_each_label_resolves_to_its_owner(self) -> None:
        # A dispatched handler is resolved off the module the table names -- so
        # that is where a patch has to land to intercept one, for every one of
        # the four labels this stage answers for.
        for label, owner_name, handler_name in _DISPATCHED_HANDLERS:
            with self.subTest(label=label):
                owner = _OWNER_MODULES[owner_name]
                self.assertEqual(
                    _stage_targets._STAGE_HANDLER_TARGETS[label],
                    (owner.__name__, handler_name),
                )
                self.assertTrue(hasattr(owner, handler_name))


if __name__ == "__main__":
    unittest.main()
