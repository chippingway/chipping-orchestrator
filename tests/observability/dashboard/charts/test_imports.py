# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Layering checks for the chart owners."""
from __future__ import annotations

import unittest

from tests.observability.observability_test_support import _planted_by_owner

_DASHBOARD = "orchestrator.observability.dashboard"

from tests.support.import_probes import BACKEND_NAMES, probe_import, side_by_side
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
# Streamlit, and cost neither in an install that does have them. The recording
# refuses both, so what answers for each install is that no import of one was
# attempted: the planted set is clean of a refused root either way.
_MODULES = (_DASHBOARD, _PACKAGE, *(f"{_PACKAGE}.{owner}" for owner in _OWNERS))


class LayeringTest(unittest.TestCase):
    """The owners reach only the theme they draw with and the read models
    they are drawn from, and nothing here -- nor the package a page opens
    them through -- loads Plotly to be imported.
    """

    def test_no_owner_reaches_outside_observability(self) -> None:
        for owner, planted in _planted_by_owner(_PACKAGE, _OWNERS).items():
            for imported in planted:
                with self.subTest(owner=owner, imported=imported):
                    self.assertTrue(
                        imported.startswith(_PERMITTED_PREFIXES)
                        or imported == "orchestrator"
                        or imported in BACKEND_NAMES,
                        f"{owner} reaches {imported}",
                    )

    def test_no_import_here_loads_plotly(self) -> None:
        for module, probe in side_by_side(probe_import, _MODULES).items():
            with self.subTest(module=module):
                self.assertEqual(probe.returncode, 0, msg=probe.stderr)
                self.assertEqual(probe.refused, ())
