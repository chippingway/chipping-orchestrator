# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Every production module imports alone, in each environment it is probed in.

A suite that has already imported half the tree resolves the other half off
what the first half left behind, so a cycle between two owners shows up only in
an interpreter nothing else has populated. Each module is imported in a fresh
interpreter of its own, one per module and per environment, and never in a
batch: a batch imports every module on top of what the ones ahead of it
planted, which is the state this sweep exists to rule out.

The subjects are read off disk, so a module is probed the day it lands and
adding, moving, or renaming one owes this sweep no edit. A list kept by hand
would exempt exactly the module nobody remembered to add to it.

Two environments are swept. The plain one goes through the cached recording
the package guards read their planted sets off, so a layering or cost question
asked about a module while its run is still cached spends no interpreter of its
own. The second refuses the optional page dependencies outright, since
Streamlit and Plotly are imported inside the function that renders with them
and every module around that function has to load in an install carrying
neither.
"""
from __future__ import annotations

import subprocess
import sys
import unittest

from tests.repository.layout_test_support import (
    PACKAGE_ROOT,
    dotted_name,
    python_files,
)
from tests.support.import_probes import probe_import, side_by_side

# The optional `dashboard` dependency group, which the default install lacks.
# Blocking the roots outright is what keeps the second environment honest on a
# machine that installed the group: a `sys.modules` scan would stay clean either
# way, while a module-scope import is refused here whether or not the package
# is on disk.
_OPTIONAL_ROOTS = ("plotly", "streamlit")

# The harness cases prove the blocking probe fails an import that would
# otherwise succeed. A blocked optional root cannot show that -- it fails in the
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

_HARNESS_PROBES = (
    ("raised", "import json"),
    ("swallowed", _SWALLOWED_IMPORT),
)

_BLOCKED_IMPORT_SCRIPT = """
import importlib.abc
import sys

_BLOCKED_ROOTS = {blocked}
_ATTEMPTED = []


class _BlockedFinder(importlib.abc.MetaPathFinder):

    def find_spec(self, fullname, path=None, target=None):
        if fullname.partition('.')[0] in _BLOCKED_ROOTS:
            _ATTEMPTED.append(fullname)
            raise ImportError(fullname)
        return None


sys.meta_path.insert(0, _BlockedFinder())
{importer}
if _ATTEMPTED:
    sys.exit('blocked import attempted: ' + ', '.join(_ATTEMPTED))
"""


def _modules() -> tuple[str, ...]:
    """Every module in the production tree, the initializers included."""
    return tuple(
        dotted_name(module, PACKAGE_ROOT) for module in python_files(PACKAGE_ROOT)
    )


def _import_blocking(
    blocked: tuple[str, ...], importer: str,
) -> subprocess.CompletedProcess[str]:
    """Run `importer` in a fresh interpreter that refuses the `blocked` roots."""
    return subprocess.run(
        [
            sys.executable,
            "-c",
            _BLOCKED_IMPORT_SCRIPT.format(blocked=blocked, importer=importer),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def _import_without_the_page_group(
    module: str,
) -> subprocess.CompletedProcess[str]:
    """Import `module` alone with the optional page dependencies refused."""
    return _import_blocking(_OPTIONAL_ROOTS, f"import {module}")


class CleanProcessImportTest(unittest.TestCase):
    """Each module imports standalone in a fresh interpreter."""

    def test_each_module_imports_standalone(self) -> None:
        probes = side_by_side(probe_import, _modules())
        for module, probe in probes.items():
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
        completed = side_by_side(_import_without_the_page_group, _modules())
        for module, run in completed.items():
            with self.subTest(module=module):
                self.assertEqual(run.returncode, 0, msg=run.stderr)

    def test_the_probe_fails_an_importable_module(self) -> None:
        for probe, importer in _HARNESS_PROBES:
            with self.subTest(probe=probe):
                completed = _import_blocking(_ALWAYS_IMPORTABLE_ROOTS, importer)
                self.assertNotEqual(completed.returncode, 0)


if __name__ == "__main__":
    unittest.main()
