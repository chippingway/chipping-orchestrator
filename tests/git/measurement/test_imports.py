# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Layering checks for measurement."""

from __future__ import annotations

import unittest

from tests.support.import_probes import CONFIGURATION_READS, probe_import, side_by_side
from tests.support.package_owners import package_owners

_PACKAGE = "orchestrator.git.measurement"

# The package and every owner under it, read off the directory so a new owner
# is held to the domain below the day it lands.
_MODULES = (
    _PACKAGE,
    *(f"{_PACKAGE}.{owner}" for owner in package_owners(_PACKAGE)),
)

# This domain reads what a checkout carries, so it may reach the git command
# and transport owners and the settings they read. Anything above that -- the
# workflow engine, its stage handlers, or an application entrypoint -- would
# invert the dependency: the gate that spends a reading lives up there, and
# an import back down would put the decision inside the reading.
_ALLOWED_ROOTS = ("orchestrator.config", "orchestrator.git")

# The root package, and what the settings read with them: the service's
# install facts, named exactly.
_ALLOWED_MODULES = ("orchestrator", *sorted(CONFIGURATION_READS))


def _imported_orchestrator_modules(module: str) -> list[str]:
    """Names of the orchestrator modules a fresh `import module` pulls in.

    A module that does not import at all is raised on rather than answered
    with an empty list, which every bound below would pass vacuously. Whether
    each module does import standalone is `tests/repository/test_clean_imports.py`'s
    check, read off this same recording.
    """
    probe = probe_import(module)
    if probe.returncode != 0:
        raise AssertionError(f"{module} does not import: {probe.stderr}")
    return sorted(probe.orchestrator_modules)


class LayeringTest(unittest.TestCase):
    """The owners import nothing from the workflow or application layers."""

    def test_the_owners_stay_in_the_git_domain(self) -> None:
        for module, probe in side_by_side(probe_import, _MODULES).items():
            with self.subTest(module=module):
                self.assertEqual(probe.returncode, 0, msg=probe.stderr)
                for imported in sorted(probe.orchestrator_modules):
                    self.assertTrue(
                        self._within_allowed_layers(imported),
                        f"{module} reaches above the git domain via {imported}",
                    )

    def test_the_record_costs_no_transport(self) -> None:
        # The model owner is what a caller recording or reading back a
        # measurement imports, and it has to stay free of the authenticated
        # transport the freeze needs: charging a reader for an askpass session
        # is what makes a data type expensive enough to copy instead.
        self.assertNotIn(
            "orchestrator.git.branch_transport",
            _imported_orchestrator_modules(
                "orchestrator.git.measurement.models",
            ),
        )

    def _within_allowed_layers(self, imported: str) -> bool:
        if imported in _ALLOWED_MODULES:
            return True
        return any(
            imported == root or imported.startswith(f"{root}.")
            for root in _ALLOWED_ROOTS
        )
