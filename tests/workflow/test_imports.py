# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Lazy-import, surface, logger-channel, and direction checks for the workflow package."""

from __future__ import annotations

import ast
import importlib
import pkgutil
import unittest
from pathlib import Path
from types import MappingProxyType
from unittest.mock import patch

from orchestrator import workflow as _workflow
from orchestrator.workflow import state as _state, transition_guard as _transition_guard
from tests.support.import_probes import probe_import
from tests.support.package_owners import package_owners, stage_side_modules

_TICK = "tick"

_TICK_OWNER = f"orchestrator.workflow.engine.{_TICK}"

# A cross-repo bound beside the scheduler, which neither tick takes.
_GLOBAL_SEMAPHORE = "global_semaphore"

# What importing the package must leave out of `sys.modules`: the dispatcher,
# the tick loop, the stage-handler tree, the git and GitHub subsystems those
# reach, the analytics recorders under them, and the config package behind those.
_DEFERRED_MODULES = (
    "orchestrator.config",
    "orchestrator.git",
    "orchestrator.github",
    "orchestrator.observability.analytics.recording",
    "orchestrator.workflow.engine",
    "orchestrator.workflow.engine.dispatch",
    _TICK_OWNER,
    "orchestrator.workflow.stages",
)

# The vocabulary, label readings, transition graph, and guard are read by the
# GitHub and git layers, so each must import without any engine or subsystem.
_LAZY_IMPORTS = (
    "orchestrator.workflow",
    "orchestrator.workflow.state",
    "orchestrator.workflow.label_reading",
    "orchestrator.workflow.transitions",
    "orchestrator.workflow.transition_guard",
)

# The prompt-delivery owners, split by job. The vocabulary is read by owners
# that only name a pinned field or a surface, so it loads nothing from the
# GitHub layer or the rest of the engine. The records are what classification
# and settlement both build on, so they load neither owner, nor the comment
# trust rules the first needs, nor the pinned-state model the second writes.
_DELIVERY_FIELDS = "orchestrator.workflow.engine.delivery_fields"

_DELIVERY_RECORDS = "orchestrator.workflow.engine.delivery_records"

_FIELDS_HELD_FROM = ("orchestrator.github", "orchestrator.workflow.engine.")

_RECORDS_HELD_FROM = (
    "orchestrator.github.comments",
    "orchestrator.github.pinned_state",
    "orchestrator.workflow.engine.prompt_delivery",
    "orchestrator.workflow.engine.delivery_settlement",
)

# The pytest output reader's owners, from the top: the sections and the
# summary lines they go to, the walk settling where each line stands, where one
# line stands, and the line shapes and exception text both layers read. Each
# loads none of the owners above it.
_PYTEST_READER = tuple(
    f"orchestrator.workflow.engine.review_findings_pytest{layer}"
    for layer in ("", "_runs", "_regions", "_shapes")
)

# The engine package, every module of which is read for the owners it imports.
_ENGINE = "orchestrator.workflow.engine"

# The owner of the operator-command readers.
_COMMAND_READERS = f"{_ENGINE}.messages"

# The engine's owners a failed verification is worded through. The stages
# that word one read them, so they name no stage owner themselves, at any
# scope. The separator makes the root match the stage tree and nothing that
# merely shares its spelling.
_VERIFY_FAILURE_NOTICES = tuple(
    f"{_ENGINE}.{owner}" for owner in ("verify_failure_notices", "rewrite_finish_notices")
)

_STAGE_TREE = "orchestrator.workflow.stages."

# The engine's owners only the dispatcher runs, which import the stage owners
# they call at module scope.
_DISPATCH_ONLY = frozenset(
    f"{_ENGINE}.{owner}" for owner in (
        "cleanup_observation", "contended_closes", "dispatch_anchor", "dispatch_closure", "dispatch_guards",
        "run_limit_dispatch",
    )
)

# The owners each pinned record family's writers and readers take their wire
# keys from.
_RECORD_KEY_OWNERS = tuple(
    f"{_ENGINE}.{owner}" for owner in ("report_record_keys", "verification_record_keys", "final_docs_keys")
)

# What those readers load nothing of: the GitHub layer and the PyGithub objects
# beneath it, which are what a GitHub double stands in for. Each root carries
# its separator, so it matches itself and what sits under it and nothing that
# merely shares its spelling.
_GITHUB_LAYER = ("github.", "orchestrator.github.")

# The vocabularies and transition guard retain one defining owner each.
_STATE_NAMES = ("ControlLabel", "WorkflowLabel")

_GUARD_NAMES = ("IllegalTransition", "guard_transition", "is_allowed_transition")

# The operator-facing log channels this package reports on. Every engine and
# stage owner spells the first literally, and the owners named below the rest:
# the transition guard its own, and the base refresh and the auto-rebase
# protocol's owners the one every git base-sync owner their routes run through
# reports on.
_WORKFLOW_CHANNEL = "orchestrator.workflow"

_BASE_SYNC_CHANNEL = "orchestrator.base_sync"

_AUTO_REBASE = "orchestrator.workflow.auto_rebase"

_OWNER_CHANNELS = MappingProxyType({
    "orchestrator.workflow.transition_guard": "orchestrator.state_machine",
    "orchestrator.workflow.engine.base_refresh": _BASE_SYNC_CHANNEL,
    **{f"{_AUTO_REBASE}.{owner}": _BASE_SYNC_CHANNEL for owner in package_owners(_AUTO_REBASE)},
})


class LazyImportTest(unittest.TestCase):
    """The package and the vocabulary beside the engine import without it.

    The engine owners import the GitHub and git layers, which import the `state`
    owner beside them and so run this initializer back. Each answer is read off
    the shared clean-interpreter recording of that one module, which reuses the
    tree-wide sweep's run of it while that run is still cached.
    """

    def test_import_reaches_no_engine_or_subsystem(self) -> None:
        # The package boundary is where an accidental eager binding is cheapest
        # to add and hardest to notice: an engine import in the initializer
        # would drag the stage tree or the analytics graph into every
        # `orchestrator.workflow` import -- and into the GitHub and git layers
        # that import the state owner beside it, which is the cycle those layers
        # would then fail to import through.
        for module in _LAZY_IMPORTS:
            with self.subTest(module=module):
                self._assert_nothing_resolved(module)

    def _assert_nothing_resolved(self, module: str) -> None:
        # The return code is read here as well as in the tree-wide sweep,
        # because a module that fails to import plants nothing at all -- and an
        # empty planted set clears every name this check holds the import away
        # from.
        probe = probe_import(module)
        self.assertEqual(probe.returncode, 0, msg=probe.stderr)
        self.assertEqual(
            [name for name in _DEFERRED_MODULES if name in probe.modules], [],
        )


class PublicSurfaceTest(unittest.TestCase):
    """The public labels, guards, and lazy tick retain their defining owners."""

    def test_names_belong_to_their_defining_modules(self) -> None:
        self.assertEqual(
            _workflow.__all__, tuple(sorted((*_STATE_NAMES, *_GUARD_NAMES, _TICK))),
        )
        for owner, names in ((_state, _STATE_NAMES), (_transition_guard, _GUARD_NAMES)):
            for name in names:
                with self.subTest(owner=owner.__name__, name=name):
                    self.assertIs(getattr(_workflow, name), getattr(owner, name))
                    self.assertEqual(getattr(owner, name).__module__, owner.__name__)

    def test_tick_drives_the_engine_owner(self) -> None:
        engine_tick = importlib.import_module(_TICK_OWNER)
        self.assertIsNot(_workflow.tick, engine_tick.tick)
        with patch.object(engine_tick, _TICK) as driven:
            _workflow.tick("gh", "spec", scheduler="scheduler")
            driven.assert_called_once_with("gh", "spec", scheduler="scheduler")

    def test_tick_takes_no_bound_beside_the_scheduler(self) -> None:
        # The exported call shape, held on the shim and the engine both: the
        # scheduler is the one way a tick's issues run at once, so neither
        # takes a cross-repo bound of its own.
        for tick in (_workflow.tick, importlib.import_module(_TICK_OWNER).tick):
            with self.subTest(owner=tick.__module__), self.assertRaisesRegex(TypeError, _GLOBAL_SEMAPHORE):
                tick("gh", "spec", **{_GLOBAL_SEMAPHORE: None})


class LoggerChannelTest(unittest.TestCase):
    """Every owner reports on the channel operators filter on.

    The name is spelled literally on each owner rather than derived from
    `__name__`, because it is what an operator's log filter and handler select
    on -- a module moved between packages must not move its own channel with it.
    """

    def test_every_owner_reports_on_its_channel(self) -> None:
        for module in self._modules_declaring_a_logger():
            with self.subTest(module=module.__name__):
                expected = _OWNER_CHANNELS.get(module.__name__, _WORKFLOW_CHANNEL)
                self.assertEqual(module.log.name, expected)

    def _modules_declaring_a_logger(self) -> list:
        found = [
            importlib.import_module(module.name)
            for module in pkgutil.walk_packages(
                _workflow.__path__, prefix=f"{_workflow.__name__}.",
            )
        ]
        return [module for module in found if hasattr(module, "log")]


class DeliveryOwnerDirectionTest(unittest.TestCase):
    """The prompt-delivery owners depend one way: vocabulary, records, then classification and settlement."""

    def test_vocabulary_loads_no_github_or_engine(self) -> None:
        probe = probe_import(_DELIVERY_FIELDS)
        self.assertEqual(probe.returncode, 0, msg=probe.stderr)
        reached = [
            name for name in sorted(probe.modules)
            if name.startswith(_FIELDS_HELD_FROM) and name != _DELIVERY_FIELDS
        ]
        self.assertEqual(reached, [])

    def test_records_load_no_trust_or_pinned_state(self) -> None:
        probe = probe_import(_DELIVERY_RECORDS)
        self.assertEqual(probe.returncode, 0, msg=probe.stderr)
        self.assertEqual(
            [name for name in _RECORDS_HELD_FROM if name in probe.modules], [],
        )



class EngineImportGraphTest(unittest.TestCase):
    """The engine's owners import one way, and none the dispatcher runs is reached from a stage it calls.

    The auto-rebase protocol's owners are read with them, since each package
    imports the other. The command readers load alone, and the verify-failure
    notices name no stage.

    A ring among the owners is a dependency whichever scope closes it: bound at
    module scope it decides whether an owner imports at all, and deferred into
    the call that needs it, it leaves the same owners unable to move apart. So
    the imports are read off the source at every scope, not off what a clean
    interpreter loads. The layering check forbids a relative import anywhere in
    the tree, so an absolute target is the only spelling there is to read.
    """

    def test_no_owner_reaches_itself_back(self) -> None:
        graph = self._owner_imports()
        self.assertTrue(any(graph.values()), msg="read no import between the owners")
        for owner in sorted(graph):
            with self.subTest(owner=owner):
                self.assertNotIn(owner, self._reached_from(owner, graph))

    def test_command_readers_load_no_github_layer(self) -> None:
        probe = probe_import(_COMMAND_READERS)
        self.assertEqual(probe.returncode, 0, msg=probe.stderr)
        reached = sorted(
            name for name in probe.modules if f"{name}.".startswith(_GITHUB_LAYER)
        )
        self.assertEqual(reached, [])

    def test_verify_failure_notices_name_no_stage(self) -> None:
        for owner in _VERIFY_FAILURE_NOTICES:
            with self.subTest(owner=owner):
                named = self._named_in(Path(importlib.import_module(owner).__file__))
                staged = [name for name in named if f"{name}.".startswith(_STAGE_TREE)]
                self.assertEqual(sorted(staged), [])

    def test_no_stage_reaches_a_dispatch_only_owner(self) -> None:
        # An owner that reaches one of them is held off too, since a stage
        # importing it closes the same cycle, and so does a developer session
        # owner: the stages import those.
        graph = self._owner_imports()
        self.assertLessEqual(_DISPATCH_ONLY, graph.keys())
        closing = _DISPATCH_ONLY.union(
            owner for owner in graph if self._reached_from(owner, graph) & _DISPATCH_ONLY
        )
        sources = stage_side_modules()
        self.assertTrue(sources, msg="read no stage module")
        for source in sources:
            with self.subTest(stage=source.parts[-2:]):
                self.assertEqual(sorted(self._named_in(source) & closing), [])

    def _owner_imports(self) -> dict[str, frozenset[str]]:
        owners = [
            f"{package}.{leaf}" for package in (_ENGINE, _AUTO_REBASE) for leaf in package_owners(package)
        ]
        return {
            owner: self._named_in(Path(importlib.import_module(owner).__file__)).intersection(owners)
            for owner in owners
        }

    def _named_in(self, source: Path) -> frozenset[str]:
        # `from engine import x` names its owner by the name it takes out of
        # the package and `from engine.x import name` by the module, so both
        # are kept.
        named: set[str] = set()
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                module = node.module
                named.add(module)
                named.update(f"{module}.{alias.name}" for alias in node.names)
            elif isinstance(node, ast.Import):
                named.update(alias.name for alias in node.names)
        return frozenset(named)

    def _reached_from(self, owner: str, graph: dict[str, frozenset[str]]) -> set[str]:
        reached: set[str] = set()
        pending = list(graph[owner])
        while pending:
            current = pending.pop()
            if current not in reached:
                reached.add(current)
                pending.extend(graph[current])
        return reached


class RecordKeyOwnerTest(unittest.TestCase):
    """Each record family's wire keys sit in an owner holding nothing else, and no key is spelled twice."""

    def test_each_key_spelled_once_and_nothing_else(self) -> None:
        spelled: dict[str, str] = {}
        for owner in _RECORD_KEY_OWNERS:
            for statement in self._statements_of(owner):
                with self.subTest(owner=owner, statement=ast.unparse(statement)):
                    key = self._key_spelled_by(statement)
                    self.assertIsNone(spelled.get(key), msg=f"{key!r} is spelled twice")
                    spelled[key] = owner
        self.assertTrue(spelled, msg="read no key from the record key owners")

    def _statements_of(self, owner: str) -> list[ast.stmt]:
        """Every top-level statement of `owner` past its docstring and its future import."""
        source = Path(importlib.import_module(owner).__file__).read_text(encoding="utf-8")
        return [
            statement for statement in ast.parse(source).body[1:]
            if not (isinstance(statement, ast.ImportFrom) and statement.module == "__future__")
        ]

    def _key_spelled_by(self, statement: ast.stmt) -> str:
        """The string one statement binds to one name, failing on a statement of any other kind."""
        self.assertIsInstance(statement, ast.Assign)
        self.assertEqual(len(statement.targets), 1)
        self.assertIsInstance(statement.targets[0], ast.Name)
        self.assertIsInstance(statement.value, ast.Constant)
        self.assertIsInstance(statement.value.value, str)
        return statement.value.value


class PytestReaderDirectionTest(unittest.TestCase):
    """The pytest output reader's owners depend one way: sections, then run structure, then line shapes."""

    def test_no_owner_loads_one_above_it(self) -> None:
        for depth, owner in enumerate(_PYTEST_READER):
            with self.subTest(owner=owner):
                probe = probe_import(owner)
                self.assertEqual(probe.returncode, 0, msg=probe.stderr)
                above = [name for name in _PYTEST_READER[:depth] if name in probe.modules]
                self.assertEqual(above, [])
