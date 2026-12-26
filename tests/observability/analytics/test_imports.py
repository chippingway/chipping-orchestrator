# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Retired-tree, settings-knob, and layering checks for the analytics owners."""
from __future__ import annotations

import unittest
from importlib import import_module
from pathlib import Path
from types import MappingProxyType

from tests.observability.observability_test_support import (
    _imported_orchestrator_modules,
    _under,
)
from tests.support.import_probes import CONFIGURATION_READS
from tests.support.package_owners import package_owners

_PACKAGE = "orchestrator.observability.analytics"

_CONFIG_OWNER = "config"

_ENVIRONMENT_OWNER = "environment"

_INVOCATION_IDENTITY_OWNER = "invocation_identity"

_SETTINGS_OWNER = "settings"

# Every owner, read off the directory so a new one is held to the checks
# below the day it lands.
_OWNERS = package_owners(_PACKAGE)

# The knobs the settings owner binds. It declares values rather than
# callables, so they are compared against its annotations.
_KNOBS = (
    "ANALYTICS_DB_URL",
    "ANALYTICS_LOG_PATH",
    "ANALYTICS_RETENTION_DAYS",
    "TRACK_SKILL_TRIGGERS",
    "TRAJECTORY_LOG_PATH",
    "TRAJECTORY_RETENTION_DAYS",
)

# The flat tree whose responsibility the observability owners took over, whole.
# A survivor of it would be a second place a knob could be parsed from, a sink
# pruned by, a read issued through, or a replay started from.
_VACATED_TREE = "orchestrator/analytics"

# Every adapter that has to read a knob back through the owner: the append
# paths of both sinks and the prune both are bounded by, the two skill readers,
# the gate the opt-in trajectory write runs behind, the two read-path owners
# that resolve a query's URL, and the sync request that falls back to both sink
# knobs. The holder they read off is not among them -- it obtains the values by
# parsing rather than by reading one back, so it names the `environment` owner.
_CONFIG_ADAPTERS = (
    "orchestrator.observability.analytics.recording.events",
    "orchestrator.observability.analytics.recording.catalog",
    "orchestrator.observability.analytics.recording.skills",
    "orchestrator.observability.analytics.retention",
    "orchestrator.observability.analytics.trajectories.api",
    "orchestrator.observability.analytics.trajectories.persistence",
    "orchestrator.observability.analytics.query.connection_cache",
    "orchestrator.observability.analytics.query.execution",
    "orchestrator.observability.analytics.sync.run",
)

# The adapter that binds the parse, so a knob's spelling answers the same way
# for every reader of the holder. The sync request also calls the two endpoint
# parses itself, for a replay given both whose configuration refuses.
_ENVIRONMENT_ADAPTERS = ("orchestrator.observability.analytics.settings",)

# Every writer and reader of a run record's invocation identity: the
# observation payloads, the `agent_exit` record, the trajectory record, the
# recent-runs read, and the trajectory viewer's parse. Each names the one
# owner of that encoding, so no two of them can spell or read it apart.
_IDENTITY_ADAPTERS = (
    "orchestrator.observability.analytics.observations.records",
    "orchestrator.observability.analytics.recording.agent_exit",
    "orchestrator.observability.analytics.trajectories.serialize",
    "orchestrator.observability.analytics.query.agent_exits",
    "orchestrator.observability.analytics.query.observation_scans",
    "orchestrator.observability.trajectory_viewer.parsing",
)

# The one owner allowed outside the observability tree, and what it reaches:
# the `.env` the configuration loads may set any knob, and the default
# analytics sink lives under `config.LOG_DIR`, so the module that binds the
# knobs is where that dependency is paid -- the holder imports it before
# parsing, and the parse defers its own
# import to the call, so it is planted by this holder's import and by no
# other. `live_settings` names the holder inside the call in turn, so no
# producer pays for it at import.
_OUTSIDE_REACH = MappingProxyType({_SETTINGS_OWNER: ("orchestrator.config",)})


def _reachable(imported: str, allowed: tuple[str, ...]) -> bool:
    """Whether an owner allowed `allowed` outside the tree may plant `imported`.

    The settings come with what they read: the service's install facts and
    the agent backend names, named exactly.
    """
    if _under(imported, allowed):
        return True
    return "orchestrator.config" in allowed and imported in CONFIGURATION_READS


def _qualified(owner: str) -> str:
    return f"{_PACKAGE}.{owner}"


class VacatedTreeTest(unittest.TestCase):
    """Nothing of the flat tree the owners took over is left behind."""

    def test_the_vacated_tree_is_gone(self) -> None:
        repository_root = Path(import_module("orchestrator").__file__).parents[1]
        self.assertFalse(repository_root.joinpath(_VACATED_TREE).exists())


class SettingsHolderTest(unittest.TestCase):
    """The settings holder's annotated names are exactly the analytics knobs."""

    def test_the_settings_owner_binds_every_knob(self) -> None:
        # It declares values rather than callables, so what it answers for is
        # the annotated set: a seventh knob parsed but left unbound, or one
        # bound here and nowhere read, would show up as a difference.
        holder = import_module(_qualified(_SETTINGS_OWNER))
        self.assertEqual(tuple(sorted(holder.__annotations__)), _KNOBS)


class LayeringTest(unittest.TestCase):
    """The owners reach nothing outside, and every adapter names them."""

    def test_no_owner_reaches_outside_the_package(self) -> None:
        for owner in _OWNERS:
            allowed = _OUTSIDE_REACH.get(owner, ())
            planted = _imported_orchestrator_modules(_qualified(owner))
            for imported in planted:
                with self.subTest(owner=owner, imported=imported):
                    self.assertTrue(
                        imported.startswith(("orchestrator.observability", "orchestrator._package"))
                        or imported == "orchestrator"
                        or _reachable(imported, allowed),
                        f"{owner} reaches {imported}",
                    )

    def test_every_adapter_names_the_config_owner(self) -> None:
        # Each adapter reads its knobs back off the holder through the config
        # owner. The sync request parses its two endpoints itself only where
        # the configuration refuses a replay given both, and reads them back
        # the same way otherwise.
        for adapter in _CONFIG_ADAPTERS:
            with self.subTest(adapter=adapter):
                self.assertIn(
                    _qualified(_CONFIG_OWNER),
                    _imported_orchestrator_modules(adapter),
                )

    def test_every_identity_adapter_names_its_owner(self) -> None:
        for adapter in _IDENTITY_ADAPTERS:
            with self.subTest(adapter=adapter):
                self.assertIn(
                    _qualified(_INVOCATION_IDENTITY_OWNER),
                    _imported_orchestrator_modules(adapter),
                )

    def test_the_holder_names_the_environment_owner(self) -> None:
        # The parse is reached to bind the knobs: a reader that wants a value
        # asks the holder for it rather than parsing a second time, except the
        # sync request's two endpoints where the configuration refuses.
        for adapter in _ENVIRONMENT_ADAPTERS:
            with self.subTest(adapter=adapter):
                self.assertIn(
                    _qualified(_ENVIRONMENT_OWNER),
                    _imported_orchestrator_modules(adapter),
                )


if __name__ == "__main__":
    unittest.main()
