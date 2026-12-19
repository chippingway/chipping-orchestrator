# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The sync command from an installed package, configured by its environment alone."""
from __future__ import annotations

import socket
import tempfile
import unittest
from pathlib import Path

from tests.observability.analytics.sync.sync_test_support import jsonl_log, sample_record
from tests.support.installed_package import installed_copy, launch_installed

_COMMAND = ("-m", "orchestrator.observability.analytics.sync.cli")

_LOOPBACK = "127.0.0.1"


class InstalledCommandTest(unittest.TestCase):
    """A replay launched the way a container runs it.

    A copy of the package laid out the way a wheel installs it is launched
    from a home holding no `.env`, with `REPOS` unset and only
    `ANALYTICS_LOG_PATH` and `ANALYTICS_DB_URL` exported. The replay is
    attempted against a loopback port bound and never listened on, standing in
    for a stopped database: the command reports the failed connection and
    exits 1, rather than the configuration's refusal of a package with no
    repositories.
    """

    def setUp(self) -> None:
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self._site_packages = installed_copy(scratch / "site-packages")
        self._home = scratch / "home"
        self._home.mkdir()
        closed = self.enterContext(socket.socket())
        closed.bind((_LOOPBACK, 0))
        port = closed.getsockname()[1]
        self._endpoint = f"{_LOOPBACK}:{port}/analytics"

    def test_a_replay_needs_no_repositories(self) -> None:
        with jsonl_log([sample_record()]) as log_path:
            exported = {
                "ANALYTICS_LOG_PATH": str(log_path),
                "ANALYTICS_DB_URL": f"postgresql://sync@{self._endpoint}",
            }
            launched = launch_installed(self._site_packages, self._home, _COMMAND, exported)

            connecting = f"analytics_sync: connecting to postgresql://***@{self._endpoint} (source={log_path})"
            self.assertEqual((launched.returncode, launched.stdout), (1, ""), launched.stderr)
            self.assertIn(connecting, launched.stderr)
            self.assertIn("analytics_sync: failed after", launched.stderr)
            self.assertNotIn("REPOS", launched.stderr)


if __name__ == "__main__":
    unittest.main()
