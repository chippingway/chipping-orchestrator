# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What importing a settings owner costs: nothing outside the settings package."""
from __future__ import annotations

import unittest

from tests.support.import_probes import probe_import, side_by_side
from tests.support.package_owners import package_owners

_ORCHESTRATOR = "orchestrator"

_PACKAGE = f"{_ORCHESTRATOR}.settings"

_OWNERS = package_owners(_PACKAGE)

# The root's version metadata, the package marker, and the owners beside one
# another: everything an owner here may load.
_SETTINGS_ONLY = frozenset((
    _ORCHESTRATOR,
    _PACKAGE,
    *(f"{_PACKAGE}.{owner}" for owner in _OWNERS),
))


class ConfigFreeImportTest(unittest.TestCase):
    """Each owner imports alone and plants nothing beyond the settings package.

    The service reads these formats on a host that is not set up yet, where
    importing `orchestrator.config` resolves the settings and exits; an owner
    here that reached the configuration, or anything above it, would take the
    service down with it. A fresh interpreter per owner is the only place such
    a reach shows, since a suite that has already imported the configuration
    hides it.
    """

    def test_each_owner_plants_only_settings(self) -> None:
        owners = (f"{_PACKAGE}.{owner}" for owner in _OWNERS)
        for owner, probe in side_by_side(probe_import, owners).items():
            with self.subTest(owner=owner):
                self.assertEqual(probe.returncode, 0, msg=probe.stderr)
                self.assertLessEqual(probe.orchestrator_modules, _SETTINGS_ONLY)
