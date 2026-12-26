# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Layering checks for the snapshot package."""

from __future__ import annotations

import unittest

from tests.support.import_probes import probe_import

_PACKAGE = "orchestrator.git.snapshots"

_NAMESPACE_OWNER = f"{_PACKAGE}.namespace"


class LayeringTest(unittest.TestCase):
    """The namespace is string policy and costs nothing to consult.

    It is read by the late domain's own lineage owner, which is charged for it
    on every pinned read a child's ancestry goes through -- so importing it
    must not drag the authenticated transport in behind it.
    """

    def test_the_namespace_reaches_no_transport(self) -> None:
        # An owner that did not import at all plants nothing, and nothing
        # satisfies every bound below, so the recording is read for what it
        # reports before it is read for what it planted.
        probe = probe_import(_NAMESPACE_OWNER)
        self.assertEqual(probe.returncode, 0, msg=probe.stderr)
        planted = probe.orchestrator_modules

        self.assertNotIn("orchestrator.git.branch_transport", planted)
        self.assertNotIn("orchestrator.git.ref_transport", planted)
        self.assertNotIn("orchestrator.git.commands", planted)
        self.assertNotIn("orchestrator.config", planted)


if __name__ == "__main__":
    unittest.main()
