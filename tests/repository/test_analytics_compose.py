# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Compose keeps the analytics database in an explicit external directory.

Render a copied configuration through Compose itself so short volume syntax
cannot silently enable host-directory creation, and so the data bind names
the absolute directory `POSTGRES_DATA_DIR` sets rather than anything inside
the checkout. Rendering needs the Compose CLI alone, never a daemon; a CLI
that does not answer its version probe in time -- a cold runner's -- is taken
as absent, like one that answers with an error.

Starting the copied service needs a daemon and a locally pulled image, and
shows that a wrong data directory -- missing, holding no cluster, named by a
relative path, occupied or inside the checkout when a new database is asked
for, or holding a version file without a non-empty control file beside it or
beside a file another user owns -- and a new database without its schema
script start no database and leave the directory as it was, its owners
included. The guard reads no more of a cluster than those two files and the
owners: a directory passing them without holding a cluster reaches the
image's entrypoint, which may change its mode before PostgreSQL refuses it.
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import tempfile
import unittest
from functools import partial
from pathlib import Path
from typing import Any

from tests.repository import analytics_db_test_support as support

_DATA_DIR = "POSTGRES_DATA_DIR"
_DATA_TARGET = "/var/lib/postgresql/data"
_INIT_TARGET = "/docker-entrypoint-initdb.d"
_CONFIG_ERROR = 78
_SERVICE = "analytics-db"
# Where a bind's source sits in what `_binds` reads off it.
_SOURCE = 2
# A bind as `_binds` reads it: type, whether a missing source is made, source, read-only.
_Bind = tuple[str, bool, Path, bool]
# Directories that claim a cluster with a version file, by name: the files
# each holds, and what the start guard says about it.
_CLAIMED = (
    ("incomplete", ("PG_VERSION", "keep"), "holds an incomplete database cluster"),
    ("foreign", ("PG_VERSION", "global/pg_control"), "the image's postgres user does not own"),
)
# Schema scripts a new database cannot be initialized from, by name: the
# changes that turn the script the case before left into this one. Each
# fails one condition alone -- content, readability by the image's postgres
# user, presence, being a regular file.
_UNUSABLE_SCRIPTS = (
    ("empty", partial(Path.write_bytes, data=b"")),
    (
        "unreadable", partial(Path.write_bytes, data=b"SELECT 1;\n"),
        partial(Path.chmod, mode=stat.S_IRUSR | stat.S_IWUSR),
    ),
    ("missing", Path.unlink),
    ("a directory", Path.mkdir),
)


def _rendered(analytics_db: Path, env_file: str, **settings: str) -> subprocess.CompletedProcess[str]:
    """Render the copied service from `env_file` and `settings` alone."""
    return subprocess.run(
        (
            support.DOCKER, "compose", "--env-file", env_file, "-f", str(analytics_db / "compose.yml"),
            "config", "--format", "json",
        ),
        capture_output=True, text=True, check=False, timeout=support.TIMEOUT,
        env=support.scrubbed(**settings),
    )


def _binds(rendered: dict[str, Any]) -> dict[str, _Bind]:
    """Each bind of the rendered service, by its target."""
    return {
        mount["target"]: (
            mount["type"],
            mount["bind"]["create_host_path"],
            Path(mount["source"]),
            mount.get("read_only", False),
        )
        for mount in rendered["services"][_SERVICE]["volumes"]
    }


def _owners(directory: Path) -> dict[str, int]:
    """Everything under `directory`, itself included, with its owner's uid."""
    return {
        path.relative_to(directory).as_posix(): path.stat().st_uid
        for path in (directory, *directory.rglob("*"))
    }


def _docker(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        (support.DOCKER, *arguments), capture_output=True, text=True, check=True, timeout=support.TIMEOUT,
    )


class _CopiedService(unittest.TestCase):
    """A fresh copy of `analytics-db/` under a temporary checkout per test,
    once Docker answers the probe a subclass names, else a skip with its reason.
    """

    probe: tuple[str, ...]
    unanswered: str

    def setUp(self) -> None:
        if not support.docker_answers(*self.probe):
            self.skipTest(self.unanswered)
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.analytics_db = support.copy_analytics_db(self.root / "checkout")

    def _claimed(self, name: str, files: tuple[str, ...]) -> Path:
        """A directory under the test's root holding `files`, each with a version's bytes."""
        directory = self.root / name
        for relative in files:
            (directory / relative).parent.mkdir(parents=True, exist_ok=True)
            (directory / relative).write_bytes(b"16\n")
        return directory


@unittest.skipUnless(support.DOCKER, support.COMPOSE_SKIP)
class AnalyticsComposeMountsTest(_CopiedService):
    probe = ("compose", "version")
    unanswered = support.COMPOSE_SKIP

    def test_data_bind_is_the_external_directory(self) -> None:
        external = str(self.root / "state" / "postgres")
        cases = (
            (os.devnull, {_DATA_DIR: external}),
            (str(self.analytics_db / ".env.example"), {}),
        )
        for env_file, settings in cases:
            with self.subTest(env_file=env_file):
                rendered = _rendered(self.analytics_db, env_file, **settings)
                self._assert_external(json.loads(rendered.stdout), settings.get(_DATA_DIR))

    def test_an_unset_data_directory_renders_nothing(self) -> None:
        rendered = _rendered(self.analytics_db, os.devnull)
        self.assertNotEqual(rendered.returncode, 0)
        self.assertIn(_DATA_DIR, rendered.stderr)

    def _assert_external(self, rendered: dict[str, Any], expected: str | None) -> None:
        """The data bind is absolute and outside the checkout, and neither bind creates a missing source."""
        binds = _binds(rendered)
        source = binds[_DATA_TARGET][_SOURCE]
        self.assertTrue(source.is_absolute(), source)
        self.assertFalse(source.is_relative_to(self.analytics_db.parent), source)
        self.assertEqual(
            binds,
            {
                _DATA_TARGET: ("bind", False, Path(expected or source), False),
                _INIT_TARGET: ("bind", False, self.analytics_db / "init", True),
            },
        )
        ports = rendered["services"][_SERVICE]["ports"]
        self.assertEqual({port["host_ip"] for port in ports}, {"127.0.0.1"})


@unittest.skipUnless(support.DOCKER, support.DAEMON_SKIP)
class AnalyticsComposeStartTest(_CopiedService):
    """A data directory that would put a new, empty database in the wrong place
    starts none: Compose refuses a missing source without creating it, and the
    start guard exits with EX_CONFIG on a directory holding no cluster or a
    relative path, on an occupied one or one inside the checkout, symlinks
    resolved, even when a new database is asked for, on a new database while
    the schema script is empty, unreadable, missing, or a directory, and on
    one whose version file claims a cluster that lacks its control file or
    holds files of another owner, before the image's entrypoint takes
    ownership of any of them.
    """

    probe = ("image", "inspect", support.IMAGE)
    unanswered = support.DAEMON_SKIP

    def test_a_missing_data_directory_is_not_created(self) -> None:
        missing = self.root / "missing"
        project = support.ComposeProject.create(self.analytics_db)
        self.addCleanup(project.down)
        started = project.compose(str(missing), "up", "--no-start", "--pull", "never")
        self.assertNotEqual(started.returncode, 0)
        self.assertIn("does not exist", started.stderr)
        self.assertFalse(missing.exists())

    def test_an_empty_data_directory_stays_empty(self) -> None:
        cases = (
            (str(self.root / "empty"), self.root / "empty", "holds no database cluster"),
            ("relative-data", self.analytics_db / "relative-data", "must be an absolute host path"),
        )
        for data_dir, directory, refusal in cases:
            with self.subTest(data_dir=data_dir):
                directory.mkdir()
                self.assertIn(refusal, self._refusal(data_dir))
                self.assertEqual(list(directory.iterdir()), [])

    def test_a_new_database_needs_an_empty_directory(self) -> None:
        for name in ("keep", "\n"):
            with self.subTest(name=name):
                occupied = self.root / f"occupied-{len(name)}"
                occupied.mkdir()
                (occupied / name).write_bytes(b"unrelated\n")
                owner = occupied.stat().st_uid
                refusal = self._refusal(str(occupied), POSTGRES_INITIALIZE_NEW_DATABASE="yes")
                self.assertIn("is not empty", refusal)
                self.assertEqual([path.name for path in occupied.iterdir()], [name])
                self.assertEqual(occupied.stat().st_uid, owner)

    def test_a_new_database_stays_out_of_the_checkout(self) -> None:
        inside = self.analytics_db.parent / "local-postgres"
        inside.mkdir()
        self.addCleanup(support.empty_through_container, inside)
        linked = self.root / "linked-postgres"
        linked.symlink_to(inside, target_is_directory=True)
        for data_dir in (inside, linked):
            with self.subTest(data_dir=data_dir.name):
                refusal = self._refusal(str(data_dir), POSTGRES_INITIALIZE_NEW_DATABASE="yes")
                self.assertIn("lies inside the checkout", refusal)
                self.assertEqual(list(inside.iterdir()), [])

    def test_a_new_database_needs_its_schema_script(self) -> None:
        script = self.analytics_db / "init" / "01-schema.sql"
        external = self.root / "external"
        external.mkdir()
        self.addCleanup(support.empty_through_container, external)
        for state, *changes in _UNUSABLE_SCRIPTS:
            for change in changes:
                change(script)
            with self.subTest(script=state):
                self.assertIn(
                    "a new database would lack its schema",
                    self._refusal(str(external), POSTGRES_INITIALIZE_NEW_DATABASE="yes"),
                )
                self.assertEqual(list(external.iterdir()), [])

    def test_a_claimed_cluster_must_be_whole(self) -> None:
        for name, files, refusal in _CLAIMED:
            with self.subTest(name):
                directory = self._claimed(name, files)
                owners = _owners(directory)
                self.assertIn(refusal, self._refusal(str(directory)))
                self.assertEqual(_owners(directory), owners)

    def _refusal(self, data_dir: str, **settings: str) -> str:
        """Start a project on `data_dir`, expect the guard's exit, and return what it logged."""
        project = support.ComposeProject.create(self.analytics_db)
        self.addCleanup(project.down)
        project.compose(data_dir, "up", "--detach", "--pull", "never", **settings)
        self.assertEqual(int(_docker("wait", project.name).stdout), _CONFIG_ERROR)
        return _docker("logs", project.name).stderr


if __name__ == "__main__":
    unittest.main()
