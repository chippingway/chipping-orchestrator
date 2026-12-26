# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Layering checks for the sync owners."""
from __future__ import annotations

import unittest

from tests.observability.observability_test_support import (
    _imported_orchestrator_modules,
    _run_import_probe,
)
from tests.support.import_probes import BACKEND_NAMES
from tests.support.package_owners import package_owners

_PACKAGE = "orchestrator.observability.analytics.sync"

_CLI_OWNER = "cli"

_INGEST_OWNER = "ingest"

_ROWS_OWNER = "rows"

_RUN_OWNER = "run"

# Every owner, read off the directory so a new one is held to the checks
# below the day it lands.
_OWNERS = package_owners(_PACKAGE)

# Every owner that has to obtain the row translation from a sibling: the ingest
# loop that turns each line into a batched tuple, and the run that builds the
# statement those tuples are sent under once.
_TRANSLATION_CALLERS = (_INGEST_OWNER, _RUN_OWNER)

# The driver the ingestion opens its connection with. It is imported lazily
# inside the connect helper, and nothing here dials anything at import, so a
# caller that only hashes a record or lays a row out must not pay for it -- nor
# be unable to do either on a machine with no Postgres client installed.
_DRIVER_PROBE = """
import sys
import {module}
driver = [name for name in sys.modules if name.split('.')[0] == 'psycopg']
sys.exit(', '.join(driver) if driver else 0)
"""


def _qualified(owner: str) -> str:
    return f"{_PACKAGE}.{owner}"


class LayeringTest(unittest.TestCase):
    """The owners reach only siblings, never the driver, and the command names
    the service it drives.
    """

    def test_no_owner_reaches_outside_the_package(self) -> None:
        # The agent backend names come with the usage parsers that dispatch by
        # them, from an owner that imports nothing.
        for owner in _OWNERS:
            planted = _imported_orchestrator_modules(_qualified(owner))
            for imported in planted:
                with self.subTest(owner=owner, imported=imported):
                    self.assertTrue(
                        imported.startswith(("orchestrator.observability", "orchestrator._package"))
                        or imported == "orchestrator"
                        or imported in BACKEND_NAMES,
                        f"{owner} reaches {imported}",
                    )

    def test_no_owner_plants_the_driver(self) -> None:
        for owner in _OWNERS:
            probe = _DRIVER_PROBE.format(module=_qualified(owner))
            completed = _run_import_probe(probe)
            with self.subTest(owner=owner):
                self.assertEqual(
                    completed.returncode, 0, msg=completed.stderr,
                )

    def test_every_caller_names_the_mapping_owner(self) -> None:
        for caller in _TRANSLATION_CALLERS:
            with self.subTest(caller=caller):
                self.assertIn(
                    _qualified(_ROWS_OWNER),
                    _imported_orchestrator_modules(_qualified(caller)),
                )

    def test_the_command_names_the_service_owner(self) -> None:
        # The command owns the parser, the logging, and the stdout summary; the
        # replay under them is the service owner's, so it has to name it.
        self.assertIn(
            _qualified(_RUN_OWNER),
            _imported_orchestrator_modules(_qualified(_CLI_OWNER)),
        )


if __name__ == "__main__":
    unittest.main()
