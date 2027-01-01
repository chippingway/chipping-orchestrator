# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Every production module imports alone, asking for no optional dependency.

A suite that has already imported half the tree resolves the other half off
what the first half left behind, so a cycle between two owners shows up only in
an interpreter nothing else has populated. Each module is imported in a fresh
interpreter of its own, one per module, and never in a batch: a batch imports
every module on top of what the ones ahead of it planted, which is the state
this sweep exists to rule out.

The subjects are read off disk, so a module is probed the day it lands and
adding, moving, or renaming one owes this sweep no edit. A list kept by hand
would exempt exactly the module nobody remembered to add to it.

That interpreter refuses the optional page dependencies outright, since
Streamlit and Plotly are imported inside the function that renders with them
and every module around that function has to load in an install carrying
neither. Both questions are read off the one run, through the cached recording
the package guards read their planted sets off, so a layering or cost question
asked about a module spends no interpreter of its own.
"""
from __future__ import annotations

import unittest
from collections.abc import Mapping

from tests.repository.layout_test_support import (
    PACKAGE_ROOT,
    dotted_name,
    python_files,
)
from tests.support.import_probes import (
    ImportProbe,
    probe_import,
    run_refusing,
    side_by_side,
)

# The harness cases prove the refusing probe fails an import that would
# otherwise succeed. A refused optional root cannot show that -- it fails in the
# default install with the probe or without it.
_ALWAYS_IMPORTABLE_ROOTS = ("json",)

# A module that guards its import and swallows the `ImportError` still loads
# the dependency in the install that has it, which is why the probe records the
# attempt instead of leaving the exception to decide.
_SWALLOWED_IMPORT = """
try:
    import json
except ImportError:
    pass
"""

# What such a module prints is its own: a blank line, or the name of a refused
# package, is no part of what the probe reports.
_PRINTED_AFTER_SWALLOWING = """
try:
    import json
except ImportError:
    print()
    print("json", end=" ")
"""

# Each importer beside whether its own import succeeds: the attempt is recorded
# either way, and only the one that raised takes the interpreter down with it.
_HARNESS_PROBES = (
    ("raised", "import json", False),
    ("swallowed", _SWALLOWED_IMPORT, True),
    ("printed after swallowing", _PRINTED_AFTER_SWALLOWING, True),
)


def _sweep() -> Mapping[str, ImportProbe]:
    """The recording of every module in the production tree, initializers included."""
    return side_by_side(probe_import, (
        dotted_name(module, PACKAGE_ROOT) for module in python_files(PACKAGE_ROOT)
    ))


class CleanProcessImportTest(unittest.TestCase):
    """Each module imports standalone in a fresh interpreter."""

    def test_each_module_imports_standalone(self) -> None:
        for module, probe in _sweep().items():
            with self.subTest(module=module):
                self.assertEqual(probe.returncode, 0, msg=probe.stderr)


class OptionalDependencyTest(unittest.TestCase):
    """No module reaches for Streamlit or Plotly on an ordinary import.

    What the probe answers is whether the module asked for one at all: a
    module-scope import wrapped in `try: ... except ImportError` is a load in
    every install that has the package, so the attempt is the violation and the
    exception is beside the point.
    """

    def test_each_module_imports_with_both_blocked(self) -> None:
        for module, probe in _sweep().items():
            with self.subTest(module=module):
                self.assertEqual(probe.refused, (), msg=probe.stderr)

    def test_the_sweep_refuses_both_roots(self) -> None:
        # Every guard reading a refused import trusts the sweep to refuse these
        # two, and a root it let through would be reported by none of them.
        for root in ("plotly", "streamlit"):
            with self.subTest(root=root):
                self.assertEqual(probe_import(root).refused, (root,))

    def test_the_probe_fails_an_importable_module(self) -> None:
        for name, importer, succeeds in _HARNESS_PROBES:
            with self.subTest(probe=name):
                probe = run_refusing(_ALWAYS_IMPORTABLE_ROOTS, importer)
                self.assertEqual(probe.refused, _ALWAYS_IMPORTABLE_ROOTS)
                self.assertTrue(probe.modules.isdisjoint(_ALWAYS_IMPORTABLE_ROOTS))
                self.assertEqual(probe.returncode == 0, succeeds, msg=probe.stderr)
