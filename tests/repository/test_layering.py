# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The direction every import across the production tree runs in.

The tree is four layers deep and the dependency runs one way through them: the
configuration every domain reads sits at the bottom, beside the settings
formats every layer -- the service included -- reads without resolving a
setting, the domains that do the work sit above it, the workflow decides with
them, and the launch forms compose the lot. The service package -- what an
installed orchestrator carries for setting itself up -- sits with the launch
forms, since what it holds serves an operator setting up an install. An import
that points the other way is what turns a package into a cycle, and what puts a
decision the workflow owns behind an import of the infrastructure under it.

The service's install facts are the one part of it a lower layer reads back,
and only the configuration does: whether a directory is the top of a git
checkout, and where the running package sits and an installed one keeps its
`.env`. The configuration holds its targets to the check a setup holds a clone
to and loads the file a setup writes, so both are answered on one owner each.
Those two owners are named exactly and import nothing beyond each other, which
the service package's own import checks hold them to, so reading them costs
the bottom layer nothing above itself.

The workflow vocabulary is the one domain a lower layer may read, and only
GitHub and git may do so. Its label, reading, graph, and guard owners are
named exactly so a sibling cannot inherit that permission by sharing a
prefix. Each imports without the engine or stages. The workflow initializer
re-exports labels and guards, and its tick shim imports the engine inside the
call so those lower layers can finish initializing first.

The direction is read twice, because deferring an import weakens where it
lands but not whether it should be there. At module scope -- a class body
included, since that runs on the import too -- nothing may point up at all:
that is what decides whether a package can be loaded and what it costs. Over
every scope nothing may either, past the two readings named above, and no list
exempts a module: an owner that needs a decision the layer above it makes moves
up beside that decision, or is handed the answer.

One edge inside a layer is read the same way: the analytics read side is named
only by itself and the dashboard that draws it, at any scope, so no workflow
decision or recorder reads a score, a cost, or a count back out of the
database the sink is replayed into.

One edge between two layers is closed though it points down: the workflow names
neither page package nor the vocabulary the usage parsers share, at any scope,
so a constant a stage branches on or a line the engine posts is never read off
a page or a parser.
"""
from __future__ import annotations

import unittest

from tests.repository.import_test_support import (
    every_import,
    module_scope_imports,
    names_any,
)
from tests.repository.layout_test_support import (
    PACKAGE,
    PACKAGE_ROOT,
    dotted_name,
    python_files,
)

# Bottom to top. A module may name its own layer and any layer below it.
_LAYERS = (
    ("config", "settings", "typed_values"),
    ("agents", "git", "github", "observability", "scheduler", "skills"),
    ("workflow",),
    ("__main__", "apps", "cli", "runtime", "service"),
)

_TOP = len(_LAYERS) - 1

# The typed workflow state: the two label vocabularies, the transition graph
# keyed by them, and the guard every label write passes through.
_VOCABULARY = tuple(
    f"{PACKAGE}.workflow.{owner}"
    for owner in ("state", "label_reading", "transitions", "transition_guard")
)

# The two domains typed by a workflow label: the GitHub layer reads and writes
# them, and the git layer carries them through a base sync. Nobody else has a
# reason to name anything under the workflow at import.
_VOCABULARY_READERS = (f"{PACKAGE}.git", f"{PACKAGE}.github")

_ENTRYPOINTS = tuple(f"{PACKAGE}.{domain}" for domain in _LAYERS[_TOP])

# The analytics read side, and the two trees that may name it: itself and the
# dashboard drawing what it reads.
_READ_SIDE = f"{PACKAGE}.observability.analytics.query"

_READ_SIDE_READERS = (_READ_SIDE, f"{PACKAGE}.observability.dashboard")

# The observability owners no workflow module may name: the two pages an operator
# looks at, and the JSONL vocabulary the usage parsers share.
_CLOSED_TO_THE_WORKFLOW = tuple(
    f"{PACKAGE}.observability.{owner}"
    for owner in ("dashboard", "trajectory_viewer", "usage.protocol")
)

# Whether a directory is a git checkout, and where the running package sits and
# an installed one keeps its settings: the service owners the configuration
# reads back, at any scope, and nobody else below the service.
_INSTALL_FACTS = tuple(
    f"{PACKAGE}.service.{owner}" for owner in ("checkouts", "paths")
)

_INSTALL_FACT_READER = f"{PACKAGE}.config"


def _reads_the_vocabulary(module: str, target: str) -> bool:
    """Whether one import is the declared exception rather than a breach.

    Matched on the module boundary rather than on the prefix: a sibling named
    for the owner -- `workflow.stateful` -- is a different module, and reading
    it as the vocabulary would hand every future workflow owner the exemption
    by naming itself carefully.
    """
    return names_any(target, _VOCABULARY) and module.startswith(_VOCABULARY_READERS)


def _reads_the_install_facts(module: str, target: str) -> bool:
    """Whether one import is the configuration reading the install facts.

    Matched on the module boundary like the vocabulary: a service owner named
    for one of the two -- `service.paths_writer` -- is a different module.
    """
    return names_any(module, (_INSTALL_FACT_READER,)) and names_any(target, _INSTALL_FACTS)


def _layer_of(module: str) -> int:
    """Which layer a dotted module name belongs to.

    The root package itself belongs to the bottom: it is metadata, and every
    layer is free to name it.
    """
    domain = module.split(".")[1:2]
    for depth, layer in enumerate(_LAYERS):
        if domain and domain[0] in layer:
            return depth
    return 0


def _in_package(targets: frozenset[str]) -> tuple[str, ...]:
    """The import targets that land inside the orchestrator package."""
    return tuple(sorted(
        target for target in targets
        if target == PACKAGE or target.startswith(f"{PACKAGE}.")
    ))


def _points_up(module: str, target: str) -> bool:
    """Whether one import reaches a layer the module may not name."""
    if _reads_the_vocabulary(module, target) or _reads_the_install_facts(module, target):
        return False
    return _layer_of(target) > _layer_of(module)


class DependencyDirectionTest(unittest.TestCase):
    """Loading a module binds nothing from a layer above it."""

    def test_no_module_scope_import_points_up(self) -> None:
        # The label vocabulary read by the two domains typed by it is the
        # single declared exception, so the check doubles as the guard that the
        # exception stays within its named owners and two readers: an engine or stage
        # module bound below the workflow fails here, and so does a third
        # domain reaching for the vocabulary.
        for module in python_files(PACKAGE_ROOT):
            name = dotted_name(module, PACKAGE_ROOT)
            for target in _in_package(module_scope_imports(module)):
                with self.subTest(module=name, imported=target):
                    self.assertFalse(
                        _points_up(name, target),
                        f"{name} binds {target} from the layer above it",
                    )

    def test_only_declared_hops_reach_up_at_all(self) -> None:
        # A function body is not an escape hatch: an owner that reaches over
        # the layer above it inside a call still puts that layer's decisions in
        # its own, and the deferral only hides the edge from the import graph.
        # The vocabulary and the install facts are the only upward reads
        # declared, each by the exact owner, and nothing exempts a module.
        for module in python_files(PACKAGE_ROOT):
            name = dotted_name(module, PACKAGE_ROOT)
            for target in _in_package(every_import(module)):
                with self.subTest(module=name, imported=target):
                    self.assertFalse(
                        _points_up(name, target),
                        f"{name} reaches {target} in the layer above it",
                    )

    def test_no_import_is_relative(self) -> None:
        # A relative import names its target by position rather than by owner,
        # so there is no layer to read off it and the check above would skip it
        # as though it left the package -- `from ..workflow import engine` is
        # the upward binding that would slip through. Every import in the tree
        # is absolute, which is also what makes the owner a name comes from
        # readable where it is written.
        for module in python_files(PACKAGE_ROOT):
            name = dotted_name(module, PACKAGE_ROOT)
            for target in sorted(every_import(module)):
                with self.subTest(module=name, imported=target):
                    self.assertFalse(target.startswith("."))

    def test_no_domain_module_imports_an_entrypoint(self) -> None:
        # The launch forms are what compose the domains, never what a domain
        # reads back -- at any scope, because a call-time hop into one would
        # drag the polling runtime, or Streamlit and Plotly behind a page, into
        # whatever reached for it. The install facts are the one exception,
        # and only for the configuration: they drag nothing behind them.
        for module in python_files(PACKAGE_ROOT):
            name = dotted_name(module, PACKAGE_ROOT)
            if _layer_of(name) == _TOP:
                continue
            for target in _in_package(every_import(module)):
                with self.subTest(module=name, imported=target):
                    self.assertFalse(
                        target.startswith(_ENTRYPOINTS)
                        and not _reads_the_install_facts(name, target),
                    )

    def test_only_the_dashboard_reads_analytics_back(self) -> None:
        # What the analytics database answers is an operator's to look at: a
        # decision or a recorder reading it back would make the replayed sink
        # a second workflow state, and a call-time import would hide that as
        # well as a module-scope one.
        for module in python_files(PACKAGE_ROOT):
            name = dotted_name(module, PACKAGE_ROOT)
            if name.startswith(_READ_SIDE_READERS):
                continue
            for target in _in_package(every_import(module)):
                with self.subTest(module=name, imported=target):
                    self.assertFalse(target.startswith(_READ_SIDE), f"{name} reads analytics back")

    def test_config_reads_every_install_fact(self) -> None:
        # The other direction of the exception: every fact on the list is
        # read where it is declared, so an owner that stopped being read does
        # not leave an exemption the next upward reach would inherit.
        reached = [
            target
            for module in python_files(PACKAGE_ROOT / "config")
            for target in module_scope_imports(module)
        ]
        for fact in _INSTALL_FACTS:
            with self.subTest(fact=fact):
                self.assertTrue(any(
                    target == fact or target.startswith(f"{fact}.")
                    for target in reached
                ))


class WorkflowObservationTest(unittest.TestCase):
    """The workflow names no page and no parser vocabulary."""

    def test_workflow_names_no_closed_owner(self) -> None:
        # At any scope, since a call-time import puts the same module behind a
        # decision as a module-scope one, and with no exception list: a name
        # the workflow needs moves to an owner it may read.
        for module in python_files(PACKAGE_ROOT / "workflow"):
            name = dotted_name(module, PACKAGE_ROOT)
            for target in _in_package(every_import(module)):
                with self.subTest(module=name, imported=target):
                    self.assertFalse(
                        names_any(target, _CLOSED_TO_THE_WORKFLOW),
                        f"{name} names {target}, which is closed to the workflow",
                    )
