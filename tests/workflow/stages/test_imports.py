# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Layering and dispatch-target checks for the stages package."""

from __future__ import annotations

import ast
import pkgutil
import unittest
from importlib import import_module
from pathlib import Path
from types import MappingProxyType

from orchestrator.workflow import stages as _stages
from orchestrator.workflow.engine import pickup as _pickup, stage_targets as _stage_targets
from orchestrator.workflow.state import WorkflowLabel
from tests.support.import_probes import probe_import

_PACKAGE = "orchestrator.workflow.stages"

_WORKFLOW_PACKAGE = "orchestrator.workflow"

_DECOMPOSITION = f"{_PACKAGE}.decomposition"

_BLOCKED = f"{_DECOMPOSITION}.blocked"

# Every module under the stage tree, read off disk and imported at module
# scope, so collecting this file is what plants each in `sys.modules` -- and
# what keeps an owner from being first imported by a test that has already
# reloaded the modules it binds.
_STAGE_MODULES = tuple(
    import_module(found.name)
    for found in pkgutil.walk_packages(_stages.__path__, prefix=f"{_PACKAGE}.")
)

# The module and handler each workflow label is dispatched to, and the
# unlabeled entry's pickup start. A patch has to land on the module named here
# to intercept a label's handler, so which owner a label gets is pinned here
# rather than left to whatever the engine's table says.
_HANDLER_TARGETS = MappingProxyType({
    None: ("orchestrator.workflow.engine.pickup", "_handle_pickup"),
    WorkflowLabel.DECOMPOSING: (f"{_DECOMPOSITION}.run", "_handle_decomposing"),
    WorkflowLabel.READY: (_BLOCKED, "_handle_ready"),
    WorkflowLabel.BLOCKED: (_BLOCKED, "_handle_blocked"),
    WorkflowLabel.UMBRELLA: (f"{_DECOMPOSITION}.umbrella", "_handle_umbrella"),
    WorkflowLabel.IMPLEMENTING: (f"{_PACKAGE}.implementing.handler", "_handle_implementing"),
    WorkflowLabel.DOCUMENTING: (f"{_PACKAGE}.documenting.handler", "_handle_documenting"),
    WorkflowLabel.VALIDATING: (f"{_PACKAGE}.validating.handler", "_handle_validating"),
    WorkflowLabel.IN_REVIEW: (f"{_PACKAGE}.in_review.handler", "_handle_in_review"),
    WorkflowLabel.FIXING: (f"{_PACKAGE}.fixing.handler", "_handle_fixing"),
    WorkflowLabel.RESOLVING_CONFLICT: (
        f"{_PACKAGE}.conflicts.handler", "_handle_resolving_conflict",
    ),
    WorkflowLabel.QUESTION: (f"{_PACKAGE}.question.handler", "_handle_question"),
    WorkflowLabel.DISCUSSION: (f"{_PACKAGE}.discussion.handler", "_handle_discussion"),
})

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


class DispatchTargetTest(unittest.TestCase):
    """Each label, the pickup start, and the cleanup sweep name their owner.

    `tests/workflow/engine/test_dispatch.py` proves every target imports and
    is callable; this is where which handler each one gets is held.
    """

    def test_each_label_resolves_to_its_handler(self) -> None:
        # Both key sets are walked, so a label the engine routes that is
        # missing here fails under that label, as does one it dropped.
        targets = _stage_targets._STAGE_HANDLER_TARGETS
        for label in sorted(targets.keys() | _HANDLER_TARGETS.keys(), key=str):
            with self.subTest(label=label):
                self.assertEqual(
                    targets.get(label), _HANDLER_TARGETS.get(label),
                    msg=f"handler for label {label}",
                )

    def test_the_cleanup_route_names_its_owner(self) -> None:
        # The one handler no label chooses. It is deliberately absent from the
        # label table -- an entry there would make it the handler for
        # `decomposing` and `umbrella` open or closed -- so a module renamed
        # out from under it would surface as a closed owner nothing settles.
        module_name, handler_name = _stage_targets._CLEANUP_SWEEP_TARGET

        self.assertTrue(callable(getattr(import_module(module_name), handler_name)))
        self.assertNotIn(
            _stage_targets._CLEANUP_SWEEP_TARGET,
            _stage_targets._STAGE_HANDLER_TARGETS.values(),
        )

    def test_decompose_off_start_names_its_owner(self) -> None:
        # `DECOMPOSE=off` runs the implementing handler inside the pickup tick,
        # so the pickup start reads it off the owner the label routes to, for
        # the same reason the dispatcher does.
        module_name, handler_name = _HANDLER_TARGETS[WorkflowLabel.IMPLEMENTING]
        source = Path(_pickup.__file__).read_text(encoding="utf-8")
        self.assertIn(f"from {module_name} import {handler_name}", source)


if __name__ == "__main__":
    unittest.main()
