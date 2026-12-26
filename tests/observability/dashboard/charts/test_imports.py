# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Layering checks for the chart owners."""
from __future__ import annotations

import unittest

from tests.observability.observability_test_support import (
    _imported_orchestrator_modules,
    _run_import_probe,
)

_DASHBOARD = "orchestrator.observability.dashboard"

from tests.support.import_probes import BACKEND_NAMES
from tests.support.package_owners import package_owners

_PACKAGE = f"{_DASHBOARD}.charts"

# Every owner, read off the directory so a new one is held to the checks
# below the day it lands.
_OWNERS = package_owners(_PACKAGE)

# What an owner here may reach: the theme owners a figure is drawn with, which
# is one package up, the read models whose rows it is drawn from, which are
# under the analytics query owners, and the root package every import plants on
# its way in -- with the agent backend names the usage parsers behind those
# rows dispatch by. A color, a font stack, the layout every figure is merged
# with, and the shape of a row are answers already decided there, so a builder
# names those owners rather than restating a hue, a margin, or a field of its
# own.
_PERMITTED_PREFIXES = ("orchestrator.observability", "orchestrator._package")

# Plotly ships in the optional `dashboard` dependency group, so a figure is
# built with an import inside the call rather than at module scope. Both the
# package a page reaches these builders through and the owner behind it have to
# stay importable in the default install, which carries neither Plotly nor
# Streamlit -- the tree-wide sweep in `tests/repository/test_clean_imports.py`
# proves the import is refused there, and this probe proves it is not paid for
# in an install that does have the package.
_PLOTLY_PROBE = """
import sys
import {module}
loaded = [name for name in sys.modules if name.split('.')[0] == 'plotly']
sys.exit(', '.join(loaded) if loaded else 0)
"""


def _qualified(owner: str) -> str:
    return f"{_PACKAGE}.{owner}"


class LayeringTest(unittest.TestCase):
    """The owners reach only the theme they draw with and the read models
    they are drawn from, and nothing here -- nor the package a page opens
    them through -- loads Plotly to be imported.
    """

    def test_no_owner_reaches_outside_observability(self) -> None:
        for owner in _OWNERS:
            planted = _imported_orchestrator_modules(_qualified(owner))
            for imported in planted:
                with self.subTest(owner=owner, imported=imported):
                    self.assertTrue(
                        imported.startswith(_PERMITTED_PREFIXES)
                        or imported == "orchestrator"
                        or imported in BACKEND_NAMES,
                        f"{owner} reaches {imported}",
                    )

    def test_no_import_here_loads_plotly(self) -> None:
        for module in (_DASHBOARD, _PACKAGE, *map(_qualified, _OWNERS)):
            completed = _run_import_probe(_PLOTLY_PROBE.format(module=module))
            with self.subTest(module=module):
                self.assertEqual(
                    completed.returncode, 0, msg=completed.stderr,
                )


if __name__ == "__main__":
    unittest.main()
