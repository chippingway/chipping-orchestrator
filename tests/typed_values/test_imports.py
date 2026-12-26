# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What importing a typed-value owner costs: nothing beyond itself."""
from __future__ import annotations

import unittest

from tests.support.import_probes import probe_import
from tests.support.package_owners import package_owners

_ORCHESTRATOR = "orchestrator"

_PACKAGE = f"{_ORCHESTRATOR}.typed_values"

_OWNERS = package_owners(_PACKAGE)


class DependencyFreeImportTest(unittest.TestCase):
    """Each owner imports alone and plants nothing but itself and its marker.

    The git, GitHub, and workflow layers all read typed fields with these
    readers, and the snapshot namespace, which stays cheap to import because
    the lineage reader consults it on every pinned read, asks one of them. An
    owner here that loaded the GitHub client, the configuration, or even the
    owner beside it would charge every one of those importers for it. A fresh
    interpreter per owner is the only place such a reach shows, since a suite
    that has already imported them hides it.
    """

    def test_each_owner_plants_only_itself(self) -> None:
        for owner in _OWNERS:
            with self.subTest(owner=owner):
                probe = probe_import(f"{_PACKAGE}.{owner}")
                self.assertEqual(probe.returncode, 0, msg=probe.stderr)
                allowed = frozenset((_ORCHESTRATOR, _PACKAGE, f"{_PACKAGE}.{owner}"))
                self.assertLessEqual(probe.orchestrator_modules, allowed)


if __name__ == "__main__":
    unittest.main()
