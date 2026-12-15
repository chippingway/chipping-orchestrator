# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The migration refuses what it could not carry and a service it cannot vouch for.

A backup carries the roles and every connectable database that is not a
template, but neither `postgres` nor `template1`, nor the owner of or a grant
on a built-in tablespace, so an object or a large object of their own in
either, a schema or an extension either dropped, another template or
unconnectable database, or such an owner or grant would vanish or come back
while every comparison of the connectable databases still matched; the backup
refuses each instead.
A restore recreates a `public` schema a carried database dropped, hands an
extension another role created to the bootstrap role, and gives `postgres`
back the default privileges a source revoked down to none; the compare finds
each. A recreated service whose configured database is missing
fails the service's health probe, which resolves the analytics table by name,
and `check-service`, which looks for the analytics relations there. A
rollback's `start-cluster` given a directory holding no cluster, whoever owns
it, fails without changing its owner or mode, and given a backup naming no
bootstrap role starts nothing. The tests run on disposable data directories;
without a daemon and a locally pulled image they skip.
"""
from __future__ import annotations

import stat
import subprocess
import tempfile
import time
import unittest
import uuid
from pathlib import Path

from tests.repository import analytics_db_test_support as support

_REFUSED = 1
_READY_SECONDS = 60
_INITIALIZE = "yes"
_WAIT = "--wait"
_POSTGRES = "postgres"
_ROLE = "orchestrator"
_BACKUP = "backup"
# An extension a role other than the bootstrap role creates, and so owns.
_FOREIGN_EXTENSION = (
    "CREATE ROLE analyst; GRANT CREATE ON DATABASE orchestrator_analytics TO analyst;"
    " SET ROLE analyst; CREATE EXTENSION hstore"
)
# What the restore changes, each made by statements run in a database, and
# the fingerprint lines the compare then reports: the `public` schema it adds
# back, the owner the extension had at the source, and the emptied privileges
# of `postgres` beside the default ones, which no list stands for.
_RESTORE_CHANGES = (
    ("extra", "DROP SCHEMA public"),
    ("orchestrator_analytics", _FOREIGN_EXTENSION),
    (_POSTGRES, "REVOKE ALL ON DATABASE postgres FROM PUBLIC, orchestrator"),
)
_RESTORE_REPORTS = (
    r"(?m)^\+schema\|public\|",
    r"(?m)^-extension\|hstore\|[^|]+\|analyst$",
    r"(?m)^-database\|postgres\|.*\|\{\}$",
    r"(?m)^\+database\|postgres\|.*\|f\|t\|-1\|$",
)
# What template1 can lose that a schema-only dump does not show, and the
# refusal it earns; the second case stays on the first, so it is the one the
# backup checks ahead.
_TEMPLATE_LOSSES = (
    ("DROP EXTENSION plpgsql", "database template1 lacks extensions a new cluster has"),
    ("DROP SCHEMA public", "database template1 lacks schemas a new cluster has"),
)
# What a backup would drop, each made by a statement run in a database, and
# the refusal it earns. Each case stays in place for the next, so every later
# case is one the backup checks ahead of the earlier ones. A standalone type
# has no relation, function, or schema of its own, and a large object no
# schema statement.
_DROPPED = (
    ("template1", "CREATE TYPE public.colour AS ENUM ('red')", "database template1 holds objects of its own"),
    (_POSTGRES, "SELECT lo_from_bytea(0, 'history'::bytea)", "database postgres holds large objects"),
    (_POSTGRES, "CREATE DOMAIN public.positive AS integer", "database postgres holds objects of its own"),
    (
        _POSTGRES, "CREATE DATABASE history ALLOW_CONNECTIONS false",
        "databases history are templates or refuse connections",
    ),
    (
        _POSTGRES, "CREATE ROLE analyst; GRANT CREATE ON TABLESPACE pg_default TO analyst",
        "tablespaces pg_default carry grants a new cluster lacks",
    ),
    (
        _POSTGRES, "CREATE ROLE keeper; ALTER TABLESPACE pg_default OWNER TO keeper",
        "tablespaces pg_default belong to a role other than the bootstrap role",
    ),
)


def _docker(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        (support.DOCKER, *arguments), capture_output=True, text=True, check=False, timeout=support.TIMEOUT,
    )


def _wait_ready(container: str) -> None:
    """Wait until the server in `container` accepts connections over TCP."""
    deadline = time.monotonic() + _READY_SECONDS
    while _docker("exec", container, "pg_isready", "-q", "-h", "127.0.0.1").returncode:
        if time.monotonic() > deadline:
            raise AssertionError(f"{container} accepted no connection in {_READY_SECONDS}s")
        time.sleep(1)


def _held(*paths: Path) -> tuple[tuple[int, int], ...]:
    """Each path's owner and mode."""
    held = []
    for path in paths:
        status = path.stat()
        held.append((status.st_uid, stat.S_IMODE(status.st_mode)))
    return tuple(held)


def _container_name() -> str:
    """A container name of the tests' own, never the operator's."""
    token = uuid.uuid4().hex
    return f"chipping-storage-test-{token}"


class _DisposableData(unittest.TestCase):
    """A copied checkout and an empty data directory, both thrown away after."""

    def setUp(self) -> None:
        if not support.docker_answers("image", "inspect", support.IMAGE):
            self.skipTest(support.DAEMON_SKIP)
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.analytics_db = support.copy_analytics_db(self.root / "checkout")
        self.data_dir = self.root / "postgres"
        self.data_dir.mkdir()
        self.addCleanup(support.empty_through_container, self.data_dir)

    def _psql(self, container: str, database: str, statement: str) -> None:
        """Run `statement` in `database` on `container`, which has to take it."""
        ran = _docker("exec", container, "psql", "-U", _ROLE, "-d", database, "-c", statement)
        self.assertEqual(ran.returncode, 0, ran.stderr)

    def _start(self, *arguments: str, **settings: str) -> support.ComposeProject:
        """Start a copied service on the shared data directory with `settings`."""
        project = support.ComposeProject.create(self.analytics_db)
        self.addCleanup(project.down)
        started = project.compose(
            str(self.data_dir), "up", "--detach", "--pull", "never", *arguments, **settings,
        )
        self.assertEqual(started.returncode, 0, started.stderr)
        return project


@unittest.skipUnless(support.DOCKER, support.DAEMON_SKIP)
class MigrationRefusalTest(_DisposableData):
    def test_backup_refuses_what_it_would_drop(self) -> None:
        source = self._start(_WAIT, POSTGRES_INITIALIZE_NEW_DATABASE=_INITIALIZE)
        for database, statement, refusal in _DROPPED:
            with self.subTest(refusal):
                refused = self._backup_after(source.name, database, statement)
                self.assertEqual(refused.returncode, _REFUSED, refused.stderr)
                self.assertIn(refusal, refused.stderr)

    def test_a_missing_database_is_refused(self) -> None:
        self._start(_WAIT, POSTGRES_INITIALIZE_NEW_DATABASE=_INITIALIZE).down()
        other = self._start(POSTGRES_DB="other")
        _wait_ready(other.name)
        checked = support.run_script(self.analytics_db, "check-service", other.name, str(self.data_dir))
        self.assertEqual(checked.returncode, _REFUSED, checked.stdout)
        self.assertIn("does not serve the analytics schema in database other", checked.stderr)
        probe = _docker("inspect", "--format", "{{index .Config.Healthcheck.Test 1}}", other.name).stdout
        self.assertNotEqual(_docker("exec", other.name, "sh", "-c", probe).returncode, 0)

    def test_backup_refuses_what_a_template_lacks(self) -> None:
        source = self._start(_WAIT, POSTGRES_INITIALIZE_NEW_DATABASE=_INITIALIZE)
        for statement, refusal in _TEMPLATE_LOSSES:
            with self.subTest(refusal):
                refused = self._backup_after(source.name, "template1", statement)
                self.assertEqual(refused.returncode, _REFUSED, refused.stderr)
                self.assertIn(refusal, refused.stderr)

    def test_compare_finds_what_the_restore_changes(self) -> None:
        source = self._start(_WAIT, POSTGRES_INITIALIZE_NEW_DATABASE=_INITIALIZE)
        self._psql(source.name, _POSTGRES, "CREATE DATABASE extra")
        for change in _RESTORE_CHANGES:
            self._psql(source.name, *change)
        evidence = self.root / "evidence"
        compared = support.run_script(
            self.analytics_db, "compare", source.name, self._restored(source.name), str(evidence),
        )
        self.assertEqual(compared.returncode, _REFUSED, compared.stdout)
        for reported in _RESTORE_REPORTS:
            self.assertRegex((evidence / "fingerprint.diff").read_text(encoding="utf-8"), reported)

    def _backup_after(self, container: str, database: str, statement: str) -> subprocess.CompletedProcess[str]:
        """Run `statement` in `database`, back the cluster up into a new
        directory, and show a refused backup left nothing there.
        """
        self._psql(container, database, statement)
        backup = Path(tempfile.mkdtemp(prefix="backup-", dir=self.root))
        backed_up = support.run_script(self.analytics_db, _BACKUP, container, str(backup))
        if backed_up.returncode:
            self.assertEqual(list(backup.iterdir()), [])
        return backed_up

    def _restored(self, source: str) -> str:
        """Back `source` up, restore it into a new directory, and name the container serving it."""
        backup = self.root / _BACKUP
        backed_up = support.run_script(self.analytics_db, _BACKUP, source, str(backup))
        self.assertEqual(backed_up.returncode, 0, backed_up.stderr)
        data_dir = self.root / "restored"
        data_dir.mkdir()
        self.addCleanup(support.empty_through_container, data_dir)
        container = _container_name()
        self.addCleanup(_docker, "rm", "--force", container)
        restored = support.run_script(
            self.analytics_db, "restore", support.IMAGE, str(data_dir), str(backup), container,
            str(support.free_ports(1)[0]),
        )
        self.assertEqual(restored.returncode, 0, restored.stderr)
        return container


@unittest.skipUnless(support.DOCKER, support.DAEMON_SKIP)
class RollbackStartTest(_DisposableData):
    """`start-cluster` runs the image as its own PostgreSQL user, which can
    take ownership of nothing, and checks for a cluster before the image's
    entrypoint runs. So a wrong directory -- one holding no cluster, whether
    the test's user or the image's owns it -- stops the container with its
    owner and mode as they were, and the script stops waiting with it. A
    whole cluster whose backup names no bootstrap role gets no container.
    """

    def test_a_wrong_directory_keeps_its_owner(self) -> None:
        backup = self.root / _BACKUP
        backup.mkdir()
        (backup / "bootstrap-role").write_text(f"{_ROLE}\n", encoding="utf-8")
        (self.data_dir / "keep").write_bytes(b"unrelated\n")
        for directory in (self.data_dir, self._owned_by_postgres()):
            with self.subTest(directory.name):
                held = _held(directory)
                started = self._start_cluster(directory, backup, _container_name())
                self.assertEqual(started.returncode, _REFUSED, started.stderr)
                self.assertIn("stopped before it accepted connections", started.stderr)
                self.assertEqual(_held(directory), held)

    def test_a_missing_bootstrap_role_starts_nothing(self) -> None:
        self._start(_WAIT, POSTGRES_INITIALIZE_NEW_DATABASE=_INITIALIZE).down()
        container = _container_name()
        refused = self._start_cluster(self.data_dir, self.root / _BACKUP, container)
        self.assertEqual(refused.returncode, _REFUSED, refused.stdout)
        self.assertIn("names no bootstrap role", refused.stderr)
        self.assertNotEqual(_docker("container", "inspect", container).returncode, 0)

    def _owned_by_postgres(self) -> Path:
        """A directory under the test's root that the image's postgres user owns, at mode 0750."""
        directory = self.root / "claimed"
        directory.mkdir()
        self.addCleanup(support.empty_through_container, directory)
        handed = _docker(
            "run", "--rm", "--network", "none", "--pull", "never",
            "--mount", f"type=bind,source={directory},target=/scratch",
            support.IMAGE, "sh", "-c", "chown postgres /scratch && chmod 0750 /scratch",
        )
        self.assertEqual(handed.returncode, 0, handed.stderr)
        return directory

    def _start_cluster(self, directory: Path, backup: Path, container: str) -> subprocess.CompletedProcess[str]:
        """Start `directory` as a rollback does, in `container`."""
        self.addCleanup(_docker, "rm", "--force", container)
        return support.run_script(
            self.analytics_db, "start-cluster", support.IMAGE, str(directory), str(backup), container,
            str(support.free_ports(1)[0]),
        )


if __name__ == "__main__":
    unittest.main()
