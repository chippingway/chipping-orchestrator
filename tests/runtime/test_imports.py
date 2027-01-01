# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Import-cost and layering checks for the runtime."""
from __future__ import annotations

import unittest

from tests.support.import_probes import probe_import, side_by_side
from tests.support.package_owners import package_owners

_ORCHESTRATOR = "orchestrator"

_PACKAGE = f"{_ORCHESTRATOR}.runtime"

# Every owner, read off the directory so a new one is held to the direction
# below the day it lands.
_MODULES = tuple(f"{_PACKAGE}.{owner}" for owner in package_owners(_PACKAGE))

# The composition point above the owners, and the launch forms that reach it.
# An owner that named one of them would put the startup order behind an import
# of the thing being started.
_COMPOSITION_MODULES = (
    f"{_ORCHESTRATOR}.cli",
    f"{_ORCHESTRATOR}.__main__",
    f"{_ORCHESTRATOR}.apps",
)

# What `import orchestrator` alone plants, so the cost checks can hold a module
# to its own chain and nothing besides.
_ROOT_MODULES = (_ORCHESTRATOR,)

# The owner `run --help` is answered from, read before any owner that resolves the
# configuration is imported.
_OPTIONS_MODULE = f"{_PACKAGE}.options"


def _planted(module: str) -> frozenset[str]:
    """Names of the modules a fresh `import module` leaves loaded.

    A module that does not import at all is raised on rather than answered with
    an empty set, which every bound below would pass vacuously.
    """
    probe = probe_import(module)
    if probe.returncode != 0:
        raise AssertionError(f"{module} does not import: {probe.stderr}")
    return probe.modules


def _planted_here(module: str) -> tuple[str, ...]:
    """The orchestrator modules a fresh `import module` leaves loaded, sorted."""
    return tuple(sorted(
        name for name in _planted(module) if name.startswith(_ORCHESTRATOR)
    ))


class ImportCostTest(unittest.TestCase):
    """No owner pulls the composition back, and the package costs no owner.

    Each answer is read off a fresh interpreter's import of that one module, so
    an owner that reached back up to `cli` -- or sideways into an app -- shows
    up here rather than in whichever run happened to import the package first.
    """

    def test_each_owner_imports_without_the_cli(self) -> None:
        for module, probe in side_by_side(probe_import, _MODULES).items():
            with self.subTest(module=module):
                self.assertEqual(probe.returncode, 0, msg=probe.stderr)
                self.assertEqual(
                    sorted(probe.modules & frozenset(_COMPOSITION_MODULES)),
                    [],
                )

    def test_naming_the_package_costs_no_owner(self) -> None:
        self.assertEqual(
            _planted_here(_PACKAGE),
            tuple(sorted((*_ROOT_MODULES, _PACKAGE))),
        )

    def test_the_options_owner_loads_no_configuration(self) -> None:
        # Anything it planted beyond its own chain would be imported before
        # the command line is read, and every other owner resolves and
        # validates the settings as it is imported -- so `--help` would answer
        # only on a host whose configuration already holds up.
        self.assertEqual(
            _planted_here(_OPTIONS_MODULE),
            tuple(sorted((*_ROOT_MODULES, _PACKAGE, _OPTIONS_MODULE))),
        )
