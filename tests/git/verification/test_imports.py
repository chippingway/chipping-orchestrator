# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Layering checks for verification."""

from __future__ import annotations

import unittest

from tests.support.import_probes import CONFIGURATION_READS, probe_import, side_by_side
from tests.support.package_owners import package_owners

_PACKAGE = "orchestrator.git.verification"

# Verification owns result classification for a worktree, so it may reach the
# git command owner and the settings it reads. Anything above that -- the
# workflow engine, its stage handlers, or an application entrypoint -- would
# invert the dependency and let a `git status` probe drag the tick loop into
# its import graph.
_ALLOWED_ROOTS = ("orchestrator.config", "orchestrator.git")

# The root package, and what the settings read with them: the service's
# install facts, named exactly.
_ALLOWED_MODULES = ("orchestrator", *sorted(CONFIGURATION_READS))

# The two owners that spawn the verify commands, held to the direction below
# rather than to the domain.
_SUBPROCESS_OWNERS = (
    "orchestrator.git.verification.process",
    "orchestrator.git.verification.runner",
)

# Every other owner, read off the directory so a new one is held to the domain
# the day it lands.
_RESULT_OWNERS = tuple(
    f"{_PACKAGE}.{owner}"
    for owner in package_owners(_PACKAGE)
    if f"{_PACKAGE}.{owner}" not in _SUBPROCESS_OWNERS
)

# The process and runner owners additionally borrow the agent package's
# process-group operations, its registry, and its credential filter, which drag
# the agent models' usage parser in with them, so an allowlist would not
# describe their graph. What they still owe is the direction of the dependency,
# checked as a prefix so every owner under the workflow and base-sync packages
# is covered too. Base sync is the sharpest of those: its rewrite readings and
# its pre-PR rebase call these very probes, so one read back the other way
# would close the loop.
_FORBIDDEN_PREFIXES = (
    "orchestrator.cli",
    "orchestrator.git.base_sync",
    "orchestrator.runtime",
    "orchestrator.workflow",
)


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

    def test_result_owners_stay_in_the_git_domain(self) -> None:
        for module, probe in side_by_side(probe_import, _RESULT_OWNERS).items():
            with self.subTest(module=module):
                self.assertEqual(probe.returncode, 0, msg=probe.stderr)
                for imported in sorted(probe.orchestrator_modules):
                    self.assertTrue(
                        self._within_allowed_layers(imported),
                        f"{module} reaches above the git domain via {imported}",
                    )

    def test_subprocess_owners_stay_below_workflow(self) -> None:
        for module in _SUBPROCESS_OWNERS:
            with self.subTest(module=module):
                for imported in _imported_orchestrator_modules(module):
                    self.assertFalse(
                        imported.startswith(_FORBIDDEN_PREFIXES),
                        f"{module} inverts the dependency via {imported}",
                    )

    def _within_allowed_layers(self, imported: str) -> bool:
        if imported in _ALLOWED_MODULES:
            return True
        return any(
            imported == root or imported.startswith(f"{root}.")
            for root in _ALLOWED_ROOTS
        )
