# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The sync command from an installed package, configured by its environment alone."""
from __future__ import annotations

import socket
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.observability.analytics.sync.sync_test_support import jsonl_log, sample_record
from tests.support.checkouts import make_checkout
from tests.support.installed_package import installed_copy, launch_installed

_COMMAND = ("-m", "orchestrator.observability.analytics.sync.cli")

_LOOPBACK = "127.0.0.1"

_PASSFILE = "pgpass"

# A replay whose connection factory reports what the driver would dial and the
# password file libpq would read from its environment, then stops.
_REPORT_THE_DIAL = """
import os
from orchestrator.observability.analytics.sync import run

def dial(url):
    print(url, os.environ.get("PGPASSFILE"))
    raise SystemExit(0)

run.sync_jsonl_to_postgres(connect=dial)
"""


class InstalledCommandTest(unittest.TestCase):
    """A replay given both of its values, with no repositories configured.

    A copy of the package laid out the way a wheel installs it is launched
    from a home holding no `.env`, with `REPOS` unset. Given
    `ANALYTICS_LOG_PATH` and `ANALYTICS_DB_URL` as exported variables alone,
    as a container runs it, the replay is attempted against a loopback port
    bound and never listened on, standing in for a stopped database: the
    command reports the failed connection and exits 1, rather than the
    configuration's refusal of a package with no repositories. Given both as
    arguments, with nothing exported, a file that does not exist yet is the
    configured no-op it is anywhere else, and so it is given both as settings
    in the installed `.env` alone; a `.env` giving the URL alone leaves the
    path to the configuration's default, which refuses a package with no
    repositories. Where the home holds the installed `.env`, its libpq
    settings reach the driver beside both exported values, whether that `.env`
    names repositories or not.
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
        self._url = f"postgresql://sync@{self._endpoint}"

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

    def test_both_arguments_need_no_repositories(self) -> None:
        absent = self._home / "absent.jsonl"
        options = ("--log-path", str(absent), "--db-url", f"postgresql://sync@{self._endpoint}")
        launched = launch_installed(self._site_packages, self._home, (*_COMMAND, *options), {})

        self.assertEqual(launched.returncode, 0, launched.stderr)
        self.assertIn(f"analytics_sync: {absent} does not exist yet; nothing to sync", launched.stderr)
        self.assertIn("analytics_sync: inserted=0 duplicate=0", launched.stdout)

    def test_a_dotenv_pair_needs_no_repositories(self) -> None:
        absent = self._home / "absent.jsonl"
        self._install_dotenv(f"ANALYTICS_LOG_PATH={absent}\nANALYTICS_DB_URL={self._url}\n")
        given = launch_installed(self._site_packages, self._home, _COMMAND, {})
        self._install_dotenv(f"ANALYTICS_DB_URL={self._url}\n")
        defaulted = launch_installed(self._site_packages, self._home, _COMMAND, {})

        self.assertEqual(given.returncode, 0, given.stderr)
        self.assertIn(f"analytics_sync: {absent} does not exist yet; nothing to sync", given.stderr)
        self.assertEqual((defaulted.returncode, defaulted.stdout), (1, ""))
        self.assertTrue(defaulted.stderr.startswith("orchestrator: REPOS is unset"), defaulted.stderr)

    def test_the_installed_dotenv_reaches_the_driver(self) -> None:
        repos = f"REPOS=acme/api|{make_checkout(self._home / 'clone')}|main\n"
        passfile = self._home / _PASSFILE
        for named, repositories in (("with repositories", repos), ("without repositories", "")):
            with self.subTest(named):
                self._install_dotenv(f"{repositories}PGPASSFILE={passfile}\n")
                launched = self._report_the_dial()

                self.assertEqual(launched.returncode, 0, launched.stderr)
                self.assertEqual(launched.stdout, f"{self._url} {passfile}\n")

    def _install_dotenv(self, text: str) -> None:
        """Write `text` as the `.env` an installed package reads from this home."""
        dotenv = self._home / ".config" / "chipping-orchestrator" / ".env"
        dotenv.parent.mkdir(parents=True, exist_ok=True)
        dotenv.write_text(text, encoding="utf-8")

    def _report_the_dial(self) -> subprocess.CompletedProcess[str]:
        """Launch the dial report with both values exported."""
        with jsonl_log([sample_record()]) as log_path:
            exported = {"ANALYTICS_LOG_PATH": str(log_path), "ANALYTICS_DB_URL": self._url}
            return launch_installed(self._site_packages, self._home, ("-c", _REPORT_THE_DIAL), exported)


if __name__ == "__main__":
    unittest.main()
