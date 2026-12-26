# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Import-boundary checks for the service package."""
from __future__ import annotations

import unittest

from tests.support.import_probes import (
    BACKEND_NAMES,
    CONFIGURATION_READS,
    ImportProbe,
    probe_import,
    side_by_side,
)
from tests.support.package_owners import package_owners

_ORCHESTRATOR = "orchestrator"

_PACKAGE = f"{_ORCHESTRATOR}.service"

# Every module of the package -- the initializer and each owner on disk -- by
# dotted name, so a module added here is held to the boundary below the day it
# lands.
_MODULES = (_PACKAGE, *(
    f"{_PACKAGE}.{owner}" for owner in package_owners(_PACKAGE)
))


def _outside_reach(probe: ImportProbe) -> frozenset[str]:
    """What a recorded import loaded from `orchestrator` beyond the package's reach.

    That reach is the root package, this package, and the agent backend names'
    owner and marker, which the answer validator checks an agent against.
    """
    return frozenset(
        name for name in probe.orchestrator_modules
        if name not in {_ORCHESTRATOR, _PACKAGE, *BACKEND_NAMES}
        and not name.startswith(f"{_PACKAGE}.")
    )


class ImportBoundaryTest(unittest.TestCase):
    """Each module imports alone and loads nothing of the runtime.

    `orchestrator.config` above all stays out, since importing it resolves the
    settings and an installed package with no `REPOS` exits there -- the state
    a first setup starts in -- and so does the GitHub client, which reads its
    token through it. A fresh interpreter per module is the only place a stray
    import shows: a suite that has already imported the settings would resolve
    them off what that left behind.
    """

    def test_no_module_loads_outside_the_package(self) -> None:
        for module, probe in side_by_side(probe_import, _MODULES).items():
            with self.subTest(module=module):
                self.assertEqual(probe.returncode, 0, msg=probe.stderr)
                self.assertEqual(_outside_reach(probe), frozenset())


class ConfigurationReadsTest(unittest.TestCase):
    """Importing the configuration plants the install facts, the backend names, and no other owner.

    The configuration reads `checkouts` and `paths` back from below, and the
    agent backend names off their config-free owner, and the guards that let a
    module pay for the settings admit exactly the set declared beside the
    probes; this is where that set is held to what an import of the
    configuration really loads outside its own package.
    """

    def test_config_plants_only_what_it_reads(self) -> None:
        configuration = f"{_ORCHESTRATOR}.config"
        probe = probe_import(configuration)
        self.assertEqual(probe.returncode, 0, msg=probe.stderr)
        planted = frozenset(
            name for name in probe.orchestrator_modules
            if name not in {_ORCHESTRATOR, configuration}
            and not name.startswith(f"{configuration}.")
        )
        self.assertEqual(planted, CONFIGURATION_READS)


if __name__ == "__main__":
    unittest.main()
