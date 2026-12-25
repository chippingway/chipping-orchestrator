# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Layering and dispatch-target checks for the stages package."""

from __future__ import annotations

import ast
import pkgutil
import unittest
from pathlib import Path

from orchestrator.workflow import stages as _stages
from orchestrator.workflow.engine import stage_targets as _stage_targets
from tests.support.import_probes import probe_import

_PACKAGE = "orchestrator.workflow.stages"

_WORKFLOW_PACKAGE = "orchestrator.workflow"

# The stage packages a branch is handed between, no two of which may import
# each other: a pair that does is one package split in two, which neither half
# can load or move apart from.
_HANDOFF_STAGES = frozenset(("implementing", "validating", "fixing", "conflicts"))


def _stage_packages() -> list[str]:
    """Every stage subpackage that lives under this package."""
    return [found.name for found in pkgutil.iter_modules(_stages.__path__)]


class LayeringTest(unittest.TestCase):
    """The package costs the workflow initializer above it and nothing else.

    Importing it runs the workflow initializer above it first, and the stage
    owners beneath it import the engine, which imports this package back. Both
    planted sets are read off the shared clean-interpreter recording of that
    one module, so asking costs no interpreter of its own while its run is
    still cached.
    """

    def test_import_reaches_no_handler_or_subsystem(self) -> None:
        # This is where a stage arrives, so a binding in the initializer is the
        # cheapest mistake to make and the hardest to notice: one handler bound
        # here would drag its leaves -- and the worktree, GitHub, and analytics
        # subsystems they sit on -- into every import of the package, including
        # the ones that only want a different stage.
        self.assertEqual(
            probe_import(_PACKAGE).orchestrator_modules,
            probe_import(_WORKFLOW_PACKAGE).orchestrator_modules | {_PACKAGE},
        )


class StagePackageDirectionTest(unittest.TestCase):
    """The stage packages a branch is handed between depend one way.

    Read off the source at every scope, since a pair joined only inside a call
    can no more move apart than one joined at module scope. The layering check
    forbids a relative import anywhere in the tree, so an absolute target is
    the only spelling there is to read.
    """

    def test_no_two_stage_packages_import_each_other(self) -> None:
        reached = {stage: self._stages_named_by(stage) for stage in sorted(_HANDOFF_STAGES)}
        self.assertTrue(any(reached.values()), msg="read no import between the stage packages")
        for stage, named in reached.items():
            for other in sorted(named):
                with self.subTest(stage=stage, other=other):
                    self.assertNotIn(stage, reached[other])

    def _stages_named_by(self, stage: str) -> frozenset[str]:
        """The other hand-off stages any owner of `stage` imports from, at any scope."""
        sources = (Path(_stages.__file__).parent / stage).glob("*.py")
        named = set().union(*(self._named_in(source) for source in sources))
        return frozenset(
            name.removeprefix(f"{_PACKAGE}.").partition(".")[0]
            for name in named if name.startswith(f"{_PACKAGE}.")
        ) & (_HANDOFF_STAGES - {stage})

    def _named_in(self, source: Path) -> frozenset[str]:
        # `from stages import x` names its package by the name it takes out
        # and `from stages.x import name` by the module, so both are kept.
        named: set[str] = set()
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                module = node.module
                named.add(module)
                named.update(f"{module}.{alias.name}" for alias in node.names)
            elif isinstance(node, ast.Import):
                named.update(alias.name for alias in node.names)
        return frozenset(named)


class OwnerTreeImportSiteTest(unittest.TestCase):
    """The owners under this package are where every stage answers."""

    def test_every_label_dispatches_to_an_owner_here(self) -> None:
        # A handler resolved off a module outside this tree would be a second
        # identity for the stage, and a patch on the owner would not intercept
        # the dispatched call. The unlabeled entry is skipped because an
        # unlabeled issue starts on the engine's pickup sibling, not a stage.
        stage_packages = {f"{_PACKAGE}.{stage}" for stage in _stage_packages()}
        for label, (module_name, _) in _stage_targets._STAGE_HANDLER_TARGETS.items():
            if label is None:
                continue
            with self.subTest(label=label):
                self.assertIn(module_name.rpartition(".")[0], stage_packages)


if __name__ == "__main__":
    unittest.main()
