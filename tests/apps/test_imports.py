# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Import-cost checks for the entrypoints."""
from __future__ import annotations

import unittest

from tests.support.import_probes import probe_import
from tests.support.package_owners import package_owners

_ORCHESTRATOR = "orchestrator"

_PACKAGE = f"{_ORCHESTRATOR}.apps"

_BOOTSTRAP_OWNER = "bootstrap"

_BOOTSTRAP = f"{_PACKAGE}.{_BOOTSTRAP_OWNER}"

# Every launch path is a module beside the bootstrap every one of them runs
# first, read off the directory so a new app is held to the cost rules below
# the day it lands.
_APPS = tuple(
    f"{_PACKAGE}.{owner}"
    for owner in package_owners(_PACKAGE)
    if owner != _BOOTSTRAP_OWNER
)

# What `import orchestrator` alone plants, so the cost check can hold each app
# to its own chain and nothing besides.
_ROOT_MODULES = (_ORCHESTRATOR,)

# The optional dependency group no launch path may cost at import: it is what
# the function-local imports inside the page's passes exist for.
_DASHBOARD_GROUP = ("pandas", "plotly", "streamlit")


class AppImportCostTest(unittest.TestCase):
    """Naming a launch path costs the shim, never the page behind it.

    A page is reached by name under `streamlit run` rather than through an
    importing caller, so nothing else is loaded when its shim runs: the clean
    interpreter recorded here is the one the launch itself gives it.
    """

    def test_each_app_plants_only_its_own_chain(self) -> None:
        # Every owner a page composes is imported inside the pass that reaches
        # it, because under a script launch the repo root only reaches
        # `sys.path` on the line above them. Holding the cost to the shim is
        # what keeps that ordering from being undone by a tidy-looking hoist.
        for app in _APPS:
            with self.subTest(app=app):
                self.assertEqual(
                    tuple(sorted(probe_import(app).orchestrator_modules)),
                    tuple(sorted((*_ROOT_MODULES, _PACKAGE, _BOOTSTRAP, app))),
                )

    def test_no_path_costs_the_dashboard_group(self) -> None:
        # The whole recorded set rather than the chain above: what a hoisted
        # import would cost an operator who installed the optional group is a
        # third-party root, and that is where it shows up.
        for app in _APPS:
            planted = probe_import(app).modules
            for dependency in _DASHBOARD_GROUP:
                with self.subTest(app=app, dependency=dependency):
                    self.assertNotIn(dependency, planted)


if __name__ == "__main__":
    unittest.main()
