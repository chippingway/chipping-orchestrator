# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Layering and publisher checks for observability."""
from __future__ import annotations

import unittest
from importlib import import_module

from tests.observability.observability_test_support import (
    _PUBLISHING_PACKAGES,
    _observability_modules,
    _observability_packages,
    _payable_import,
)
from tests.support.import_probes import probe_import, side_by_side

# What `import orchestrator` alone plants, so the cost check can hold each
# package to its own chain and nothing besides.
_ROOT_PACKAGE_MODULES = frozenset((
    "orchestrator",
))

# Nothing observed here is on the workflow's decision path, so the dependency
# runs one way: an application entrypoint composes these owners and no owner
# reads one back. On the tick side that is the workflow engine, the stage
# handlers, and the CLI and runtime loop under them. On the page side it is the
# two `streamlit run` targets under `apps`: those are entry points in the same
# sense the polling runtime is, they are what a migrated owner is composed
# *by*, and reading one back would drag Streamlit and Plotly in behind it.
_FORBIDDEN_PREFIXES = (
    "orchestrator.__main__",
    "orchestrator.apps",
    "orchestrator.cli",
    "orchestrator.runtime",
    "orchestrator.workflow",
)


def _package_chain(package: str) -> frozenset[str]:
    """The package itself and every parent an import of it plants."""
    parts = package.split(".")
    depths = range(1, len(parts) + 1)
    return frozenset(".".join(parts[:depth]) for depth in depths)


def _is_own_submodule(package: str, name: str, bound: object) -> bool:
    """Whether `name` binds a submodule of `package` under its own name.

    A private alias is excused the name match: that is how a publishing
    initializer holds the owner it re-exports from.
    """
    parent, _, leaf = getattr(bound, "__name__", "").rpartition(".")
    return parent == package and (name.startswith("_") or name == leaf)


def _undeclared_bindings(package: str) -> tuple[str, ...]:
    """Names an initializer binds that are neither declared nor its owners."""
    initializer = import_module(package)
    published = frozenset(initializer.__all__)
    return tuple(
        name
        for name, bound in initializer.__dict__.items()
        if not name.startswith("__")
        and name not in published
        and not _is_own_submodule(package, name, bound)
    )


class LayeringTest(unittest.TestCase):
    """Each package costs its own chain and points away from the workflow.

    Every planted set is read off the shared clean-interpreter recording of
    that one module -- the one the tree-wide sweep asserts imports standalone
    -- so the whole tree is swept for one interpreter per module rather than
    one per question.
    """

    def test_package_import_costs_only_its_own_chain(self) -> None:
        # A marker initializer binds nothing, so importing one owner must not
        # charge the importer for its siblings: a stage that wants the
        # recording path would otherwise pay for the query owners and the
        # database driver under them.
        markers = frozenset(_observability_packages()) - _PUBLISHING_PACKAGES
        for package, probe in side_by_side(probe_import, markers).items():
            with self.subTest(package=package):
                self.assertEqual(
                    probe.orchestrator_modules,
                    _ROOT_PACKAGE_MODULES | _package_chain(package),
                )

    def test_a_publishing_package_costs_its_owners(self) -> None:
        # A package that publishes a surface pays for the owners behind it,
        # which is what an importer buys by naming the package rather than
        # one of them, plus the siblings it composes -- declared per package,
        # so a new chain behind an import is a deliberate edit. What it must
        # still not pay for is anything else.
        for package in _PUBLISHING_PACKAGES:
            planted = probe_import(package).orchestrator_modules
            outside = planted - _ROOT_PACKAGE_MODULES - _package_chain(package)
            for imported in outside:
                with self.subTest(package=package, imported=imported):
                    self.assertTrue(_payable_import(package, imported))

    def test_no_module_reaches_the_workflow_layer(self) -> None:
        probes = side_by_side(probe_import, _observability_modules())
        for module, probe in probes.items():
            for imported in probe.orchestrator_modules:
                with self.subTest(module=module, imported=imported):
                    self.assertFalse(
                        imported.startswith(_FORBIDDEN_PREFIXES),
                        f"{module} inverts the dependency via {imported}",
                    )


class PublisherSurfaceTest(unittest.TestCase):
    """What a publishing package hands back is a composed owner's own object."""

    def test_a_publisher_binds_only_declared_names(self) -> None:
        # Stricter than the tree-wide publisher check, which skips private
        # names: undeclared, the only thing a publisher here may bind is a
        # submodule of its own, under its own name or the private alias it
        # re-exports through. Anything else has to be named in `__all__`.
        for package in _PUBLISHING_PACKAGES:
            with self.subTest(package=package):
                self.assertEqual(_undeclared_bindings(package), ())

    def test_a_published_name_is_its_owner_s(self) -> None:
        # A re-export binds the owner's own object at import rather than
        # wrapping or rebuilding it, so the module a published name reports is
        # the module that defines it -- which is where a reader looks for the
        # source and where an interception has to be aimed. That module is the
        # package's own or one of the siblings it composes: the record
        # envelope both sinks satisfy is owned above either of them.
        for package in _PUBLISHING_PACKAGES:
            initializer = import_module(package)
            for name in initializer.__all__:
                published = getattr(initializer, name)
                owner = import_module(published.__module__)
                with self.subTest(package=package, name=name):
                    self.assertTrue(_payable_import(package, owner.__name__))
                    self.assertIs(published, getattr(owner, name))
