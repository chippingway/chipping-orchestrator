# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The analytics sync against real Docker networks, containers, and a disposable database.

On a network of its own, the check finds the one container answering to the
database's alias as Docker itself reports it, and refuses the alias once a
second container answers to it in capitals, which Docker's DNS resolves the
alias to as well. That needs a daemon and the locally pulled `postgres:16`
image the database checks use, which also stands in for the sync image the
check only looks up.

With the runtime image built, which downloads the base image and the locked
packages and so runs only with `IMAGE_BUILD_TESTS=1`, a disposable
`postgres:16` holding the repository's schema stands in for the operator's
database on its network. A scheduled run imports the JSONL file's records, a
second imports none of them again, and the rollup and the dashboard's reads,
taken from the host over a loopback port, count each record once; the file is
left as it was, and a shell in the sync's container can neither append to it
nor create a file beside it. The container's environment holds the two
analytics settings and the password file's path, and no GitHub token the
launching shell exports. A stopped database, and one refusing the password,
each fail the run visibly, in its exit status, its output, and standard
error, and leave no container of the sync behind. An empty JSONL path turns
the replay off: a run beside the default file imports none of it.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
import unittest
from pathlib import Path

from orchestrator.observability.analytics.query import requests as read_requests, rollup_reads
from tests.repository import (
    analytics_db_test_support as analytics,
    analytics_sync_test_support as support,
    image_test_support as images,
)

_RUN = "run"
_CHECK = "check"
_ALIAS = "--network-alias"
_NETWORK = "ANALYTICS_DB_NETWORK"
_RECORDS = 3
_TS = "2026-05-25T12:00:00+00:00"
_READY_ATTEMPTS = 60
_READY_PAUSE_SECONDS = 1
_SCHEMA_PROBE = "SELECT 'public.analytics_events'::regclass"
_ROLLUP_TOTAL = "SELECT COALESCE(SUM(event_count), 0) FROM analytics_daily_rollup"
_EVENT_TOTAL = "SELECT COUNT(*) FROM analytics_events"
_IMPORTED = f"analytics_sync: inserted={_RECORDS} duplicate=0 malformed=0"
_REPLAYED = f"analytics_sync: inserted=0 duplicate={_RECORDS} malformed=0"
_STOPPED_SECONDS = "5"
# Options and command that keep a `postgres:16` container running without a
# server, for a check that only asks what answers to the alias.
_SLEEPING = ("--entrypoint", "sleep")
_NAP = ("300",)
_ANSWERED = "ANALYTICS_DB_HOST {alias} on {network}: {container}, port 5432"
_UNANSWERED = "No running container on {network} answers to {alias};"
_WRONG_PASSFILE_LINE = f"{support.DB_HOST}:5432:{support.DB_NAME}:{support.DB_USER}:not-the-password\n"
_READ_ONLY_PROBE = (
    'printf x >> "$ANALYTICS_LOG_PATH" && echo append=allowed || echo append=refused; '
    'touch "${ANALYTICS_LOG_PATH%/*}/planted" && echo create=allowed || echo create=refused; '
    "env | cut -d= -f1 | sort"
)
_SYNC_ENVIRONMENT = frozenset(("ANALYTICS_DB_URL", "ANALYTICS_LOG_PATH", "PGPASSFILE"))


def _require_daemon() -> None:
    if not analytics.docker_answers("image", "inspect", analytics.IMAGE):
        raise unittest.SkipTest(analytics.DAEMON_SKIP)


def _docker(*arguments: str) -> subprocess.CompletedProcess[str]:
    return images.docker(*arguments, timeout=support.TIMEOUT)


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class _NetworkCase(unittest.TestCase):
    """A disposable sync whose database network exists, removed with its containers."""

    def setUp(self) -> None:
        support.require_compose()
        _require_daemon()
        self.sync = support.Sync.create(self)
        self.network = self.sync.defaults[_NETWORK]
        self.assertEqual(_docker("network", "create", self.network).returncode, 0)
        self.addCleanup(_docker, "network", "rm", self.network)

    def start(self, name: str, *options: str, command: tuple[str, ...] = ()) -> None:
        """Start `postgres:16` as `name` on the network with `options`, removed with the case."""
        started = _docker(
            _RUN, "--detach", "--pull", "never", "--name", name, "--network", self.network, *options,
            analytics.IMAGE, *command,
        )
        self.assertEqual(started.returncode, 0, started.stderr)
        self.addCleanup(_docker, "rm", "--force", name)


class LiveAliasTest(_NetworkCase):
    """The check reads the database's alias off the containers Docker attaches to the network."""

    def setUp(self) -> None:
        super().setUp()
        self.sync.write(SYNC_IMAGE=analytics.IMAGE)
        self.primary = f"{self.network}-primary"

    def test_one_container_answers(self) -> None:
        self.start(self.primary, _ALIAS, support.DB_HOST, *_SLEEPING, command=_NAP)
        passed = self.sync.script(_CHECK)
        answered = _ANSWERED.format(alias=support.DB_HOST, network=self.network, container=self.primary)

        self.assertEqual(passed.returncode, 0, passed.stderr)
        self.assertIn(answered, passed.stdout)

    def test_a_second_answer_in_capitals_is_refused(self) -> None:
        impostor = f"{self.network}-impostor"
        self.start(self.primary, _ALIAS, support.DB_HOST, *_SLEEPING, command=_NAP)
        self.start(impostor, _ALIAS, support.DB_HOST.upper(), *_SLEEPING, command=_NAP)
        refused = self.sync.script(_CHECK)

        self.assertEqual(len(self._addresses()), 2)
        self.assertEqual(refused.returncode, 1)
        self.assertIn(f"2 containers on {self.network} answer to {support.DB_HOST}", refused.stderr)
        self.assertIn(self.primary, refused.stderr)
        self.assertIn(impostor, refused.stderr)

    def _addresses(self) -> set[str]:
        """The IPv4 addresses the alias resolves to on the network, as Docker's DNS answers the primary."""
        resolved = _docker("exec", self.primary, "getent", "ahostsv4", support.DB_HOST)
        self.assertEqual(resolved.returncode, 0, resolved.stderr)
        lines = resolved.stdout.splitlines()
        return {line.split()[0] for line in lines}


class _DatabaseCase(_NetworkCase):
    """A disposable database holding the repository's schema on the sync's network, and a JSONL file to replay."""

    @classmethod
    def setUpClass(cls) -> None:
        if os.environ.get(images.OPT_IN) != "1" or not images.docker_builds():
            raise unittest.SkipTest(images.BUILD_SKIP)
        _require_daemon()
        context = images.planted_checkout(cls.enterClassContext, cls.addClassCleanup)
        cls.image = images.build_image(context, cls.addClassCleanup, "--target", "runtime")

    def setUp(self) -> None:
        super().setUp()
        self.sync.write(SYNC_IMAGE=self.image)
        self.database = f"{self.network}-db"
        port = analytics.free_ports(1)[0]
        self.db_url = (
            f"postgresql://{support.DB_USER}:{support.PASSWORD}@127.0.0.1:{port}/{support.DB_NAME}"
        )
        init = self.sync.root / "init"
        shutil.copytree(analytics.ANALYTICS_DB / "init", init)
        self.start(
            self.database, _ALIAS, support.DB_HOST, "--publish", f"127.0.0.1:{port}:5432",
            "--tmpfs", "/var/lib/postgresql/data",
            "--env", f"POSTGRES_DB={support.DB_NAME}", "--env", f"POSTGRES_USER={support.DB_USER}",
            "--env", f"POSTGRES_PASSWORD={support.PASSWORD}",
            "--mount", f"type=bind,source={init},target=/docker-entrypoint-initdb.d,readonly",
        )
        self.wait_for_schema()
        self.log_path = self.sync.logs / "analytics.jsonl"
        with self.log_path.open("w", encoding=support.ENCODING) as log:
            for issue in range(1, _RECORDS + 1):
                record = {"ts": _TS, "repo": "owner/repo", "issue": issue, "event": "stage_enter"}
                log.write(json.dumps(record))
                log.write("\n")
        self.digest = _digest(self.log_path)

    def wait_for_schema(self) -> None:
        probe = (
            "exec", self.database, "psql", "-h", "127.0.0.1", "-U", support.DB_USER, "-d", support.DB_NAME,
            "-XAtqc", _SCHEMA_PROBE,
        )
        for _ in range(_READY_ATTEMPTS):
            if _docker(*probe).returncode == 0:
                return
            time.sleep(_READY_PAUSE_SECONDS)
        self.fail(f"{self.database} never served its schema")

    def scalar(self, query: str) -> int:
        import psycopg

        with psycopg.connect(self.db_url) as connection:
            return connection.execute(query).fetchone()[0]

    def output(self) -> str:
        return self.sync.output.read_text(encoding=support.ENCODING)

    def sync_containers(self) -> str:
        project = self.sync.defaults["COMPOSE_PROJECT_NAME"]
        return _docker("ps", "--all", "--quiet", "--filter", f"label=com.docker.compose.project={project}").stdout


class LiveSyncTest(_DatabaseCase):
    """One scheduled sync after another, in the runtime image, against a disposable database."""

    def test_a_replay_counts_each_record_once(self) -> None:
        for _ in range(2):
            ran = self.sync.script(_RUN)
            self.assertEqual((ran.returncode, ran.stderr), (0, ""))
        output = self.output()
        connection = read_requests.ReadConnection(db_url=self.db_url)
        series = rollup_reads.get_time_series(connection=connection)
        counted = {
            "events": self.scalar(_EVENT_TOTAL),
            "rollup": self.scalar(_ROLLUP_TOTAL),
            "summary": rollup_reads.get_summary(connection=connection).total_events,
            "time series": sum(point.count for point in series),
        }

        self.assertIn(_IMPORTED, output)
        self.assertIn(_REPLAYED, output)
        self.assertNotIn(support.PASSWORD, output)
        self.assertEqual(counted, dict.fromkeys(counted, _RECORDS))
        self.assertEqual(_digest(self.log_path), self.digest)
        self.assertEqual(self.sync_containers(), "")

    def test_the_container_cannot_change_its_inputs(self) -> None:
        probed = self.sync.compose(
            _RUN, "--rm", "--no-deps", "-T", "--entrypoint", "/bin/sh", support.SERVICE, "-c", _READ_ONLY_PROBE,
            GITHUB_TOKEN="synthetic-token",
        )
        lines = probed.stdout.splitlines()

        self.assertEqual(probed.returncode, 0, probed.stderr)
        self.assertEqual(lines[:2], ["append=refused", "create=refused"])
        self.assertIn("Read-only file system", probed.stderr)
        self.assertLessEqual(_SYNC_ENVIRONMENT, set(lines))
        self.assertNotIn("GITHUB_TOKEN", lines)
        self.assertEqual(_digest(self.log_path), self.digest)
        self.assertFalse((self.sync.logs / "planted").exists())

    def test_a_stopped_database_fails_the_run_visibly(self) -> None:
        self.assertEqual(_docker("stop", "--time", _STOPPED_SECONDS, self.database).returncode, 0)
        stopped = self.sync.script(_RUN)
        unanswered = _UNANSWERED.format(network=self.network, alias=support.DB_HOST)

        self.assertEqual(stopped.returncode, 1)
        self.assertIn(unanswered, self.output())
        self.assertIn("exit 1: the check refused the settings", stopped.stderr)
        self.assertEqual(self.sync_containers(), "")

    def test_an_empty_path_imports_nothing(self) -> None:
        self.sync.write(SYNC_IMAGE=self.image, ANALYTICS_LOG_PATH="")
        ran = self.sync.script(_RUN)

        self.assertEqual((ran.returncode, ran.stderr), (0, ""))
        self.assertIn("analytics_sync: ANALYTICS_LOG_PATH not configured; nothing to sync", self.output())
        self.assertEqual(self.scalar(_EVENT_TOTAL), 0)

    def test_a_refused_password_fails_the_run_visibly(self) -> None:
        self.sync.passfile.write_text(_WRONG_PASSFILE_LINE, encoding=support.ENCODING)
        refused = self.sync.script(_RUN)

        self.assertEqual(refused.returncode, 1)
        self.assertIn("password authentication failed", self.output())
        self.assertIn("analytics-sync: exit 1", refused.stderr)
        self.assertEqual(self.scalar(_EVENT_TOTAL), 0)
        self.assertEqual(self.sync_containers(), "")


if __name__ == "__main__":
    unittest.main()
