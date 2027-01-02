# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Layering and retired-module checks for base sync."""

from __future__ import annotations

import unittest
from importlib import import_module
from importlib.util import find_spec

from tests.support.import_probes import CONFIGURATION_READS, probe_import, side_by_side
from tests.support.package_owners import package_owners

_PACKAGE = "orchestrator.git.base_sync"

_PRE_PR_OWNER = "orchestrator.git.base_sync.pre_pr"

_STATE_OWNER = "orchestrator.git.base_sync.state"

# The branch fetch, and the checkout and remote heads read behind it.
_FETCHED_BRANCH_OWNER = "orchestrator.git.base_sync.fetched_branch"

# The typed handoffs an automatic PR base rewrite crosses the git boundary as,
# and the two owners that read and publish them.
_REWRITE_OWNERS = (
    "orchestrator.git.base_sync.rewrite_handoffs",
    "orchestrator.git.base_sync.rewrite_facts",
    "orchestrator.git.base_sync.rewrite_transport",
)

# Every owner, read off the directory so a new one is held to the direction
# below the day it lands.
_OWNERS = tuple(f"{_PACKAGE}.{owner}" for owner in package_owners(_PACKAGE))

# The workflow package an attempt is selected, started, handed on, accounted for,
# refused, and parked in.
_AUTO_REBASE = "orchestrator.workflow.auto_rebase"

# The module paths inside the package a second import site would take. The
# flat spellings beside the package are the tree-wide layout check's to refuse.
# The workflow's auto-rebase owners are read off their directory; the per-tick
# refresh, the base-rewrite coordinator, the order a crash recovery is routed
# in, and the finish of a landing -- the gated settlement of one, the bridge to
# the size gate it crossed, and the report debt it leaves -- are its engine's.
# Any of them spelled here would be a shim pointing this layer back up at the
# workflow.
_FLAT_MODULES = tuple(
    f"{_PACKAGE}.{owner}" for owner in (
        *package_owners(_AUTO_REBASE),
        "landed_settlement",
        "pr",
        "publication",
        "refresh",
        "replay_recovery",
        "report_debt",
    )
)

# The state owner exists to spell out the pinned-state keys and the label
# vocabulary one rebase attempt is routed by. The workflow label, reading,
# graph, and guard owners import without the engine or stages, and only those
# workflow owners and their marker package may be reached. Every owner is typed by that vocabulary, so
# this is also the exempt set the forbidden-prefix check below drops before it
# looks for an inverted dependency. The pre-PR owner adds only the git envelope
# its rebases run under and the repository spec they read their base ref off,
# and so do the branch fetch and its head readings, and the rewrite handoffs and
# their readers: what they hand the workflow is data, so nothing that reaches
# the GitHub layer may sit behind them.
_ALLOWED_MODULES = (
    "orchestrator",
    "orchestrator.workflow",
    "orchestrator.workflow.state",
    "orchestrator.workflow.label_reading",
    "orchestrator.workflow.transitions",
    "orchestrator.workflow.transition_guard",
)

_CONFIG = "orchestrator.config"

_ALLOWED_ROOTS = (
    (_STATE_OWNER, ("orchestrator.git",)),
    *(
        (owner, (_CONFIG, "orchestrator.git"))
        for owner in (_PRE_PR_OWNER, _FETCHED_BRANCH_OWNER, *_REWRITE_OWNERS)
    ),
)

# The client library a handoff must never carry, named by its import root.
_GITHUB_CLIENT_ROOT = "github"

# Every owner outside that layer annotates its fields and arguments with the
# composed GitHub client, which drags the analytics and usage graph in behind
# it, so an allowlist would not describe them. What every owner owes is the
# direction of the dependency: none may reach the workflow engine and its stage
# handlers, or an application entrypoint. These prefixes catch that past the
# label owner the exempt set above allows. The collaborators that do live above
# this package -- the park guard, the guarded commit a checkpoint lands as, and
# the records and evidence the rollback asks -- are reached through call-time
# imports, which is what keeps them out of this check.
_FORBIDDEN_PREFIXES = (
    "orchestrator.cli",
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
    """The owners import nothing from the base-sync leaves or above them."""

    def test_lower_owners_stay_in_their_layer(self) -> None:
        for owner, allowed_roots in _ALLOWED_ROOTS:
            with self.subTest(module=owner):
                for imported in _imported_orchestrator_modules(owner):
                    self.assertTrue(
                        self._within_layers(imported, allowed_roots),
                        f"{owner} reaches past its layer via {imported}",
                    )

    def test_owners_stay_below_base_sync_leaves(self) -> None:
        for module, probe in side_by_side(probe_import, _OWNERS).items():
            with self.subTest(module=module):
                self.assertEqual(probe.returncode, 0, msg=probe.stderr)
                for imported in sorted(probe.orchestrator_modules.difference(_ALLOWED_MODULES)):
                    self.assertFalse(
                        imported.startswith(_FORBIDDEN_PREFIXES),
                        f"{module} inverts the dependency via {imported}",
                    )

    def test_fetched_branch_loads_no_attempt_record(self) -> None:
        # The heads are read for whoever asks, so the reader knows nothing of
        # the attempt a recovery reads them for: not its keys, its records, or
        # the persistence its parks go through.
        siblings = [
            name for name in _imported_orchestrator_modules(_FETCHED_BRANCH_OWNER)
            if name.startswith(f"{_PACKAGE}.")
        ]

        self.assertEqual(siblings, [_FETCHED_BRANCH_OWNER])

    def test_data_owners_load_no_github_client(self) -> None:
        for owner in (_FETCHED_BRANCH_OWNER, *_REWRITE_OWNERS):
            with self.subTest(module=owner):
                planted = probe_import(owner).modules
                self.assertFalse(
                    any(
                        name == _GITHUB_CLIENT_ROOT
                        or name.startswith(f"{_GITHUB_CLIENT_ROOT}.")
                        for name in planted
                    ),
                    f"{owner} loads the GitHub client library",
                )

    def _within_layers(self, imported: str, allowed_roots: tuple) -> bool:
        if imported in _ALLOWED_MODULES:
            return True
        # An owner allowed the settings pays for what they read with them.
        if _CONFIG in allowed_roots and imported in CONFIGURATION_READS:
            return True
        return any(
            imported == root or imported.startswith(f"{root}.")
            for root in allowed_roots
        )


class OwnerImportSiteTest(unittest.TestCase):
    """No git spelling of a workflow responsibility sits among the owners."""

    def test_no_flat_module_exists(self) -> None:
        # Anything importable at these paths would be a second identity for a
        # route, a gate, a park, or a settlement the workflow owns -- free to
        # drift from the owner silently and invisible to a patch aimed at it.
        # Resolving the spec rather than stat-ing one path catches a copy
        # planted anywhere the interpreter would find it.
        for module in _FLAT_MODULES:
            with self.subTest(module=module):
                self.assertIsNone(find_spec(module))


class LoggerChannelTest(unittest.TestCase):
    """Every owner that logs reports on the channel an operator filters a refresh on.

    The name is spelled literally rather than derived from `__name__`, so a
    module moved between packages keeps the lines operators select.
    """

    def test_owners_keep_the_operator_channel(self) -> None:
        channels = {
            owner: getattr(import_module(owner), "log", None) for owner in _OWNERS
        }
        self.assertTrue(any(channels.values()), msg="read no logger from the owners")
        for owner, logger in channels.items():
            if logger is not None:
                with self.subTest(module=owner):
                    self.assertEqual(logger.name, "orchestrator.base_sync")
