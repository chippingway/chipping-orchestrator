# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The storage migration script's own checks, run from a copied checkout.

Copying the stopped logs, refusing paths inside the checkout, and refusing a
directory that cannot be listed need nothing but the script, so these run
wherever bash and coreutils do. The database
steps are rehearsed against disposable services in
`test_analytics_restore_rehearsal.py`.
"""
from __future__ import annotations

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import MappingProxyType

from tests.repository import analytics_db_test_support as support

_REFUSED = 1
_SHARED_LOG = 0o640
_CHECKOUT = "checkout"
_IN_CHECKOUT = "inside the checkout"
_NEVER_STARTED = "never-started"
_COPY_LOGS = "copy-logs"
_LOGS = "logs"
_UNLISTABLE = 0
_OWNER_ONLY = 0o700
# A stopped log directory as a checkout holds one: the runtime log and its
# rotation, the analytics and audit sinks with a compressed rotation, and the
# output of a maintenance job.
_LOG_TREE = MappingProxyType({
    "orchestrator.log": b"tick\n",
    "orchestrator.log.1": b"older tick\n",
    "analytics.jsonl": b'{"event": "stage_enter"}\n',
    "events.jsonl.1.gz": b"\x1f\x8b\x08\x00",
    "cron/analytics-sync.cron.log": b"inserted=1\n",
})
_LISTING = tuple(sorted(f"./{relative}" for relative in _LOG_TREE))
# A command line given a path it must refuse, and what the refusal says.
_Refusal = tuple[tuple[str, ...], str]


def _tree(root: Path) -> dict[str, tuple[bytes, int]]:
    """Every file under `root` by relative path, with its bytes and mode."""
    return {
        str(path.relative_to(root)): (
            path.read_bytes(),
            stat.S_IMODE(path.stat().st_mode),
        )
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _listed(manifest: Path) -> tuple[str, ...]:
    """The relative paths a checksum manifest names, sorted."""
    lines = manifest.read_text(encoding="utf-8").splitlines()
    named = (line.split(maxsplit=1)[1] for line in lines)
    return tuple(sorted(named))


class _CopiedScript(unittest.TestCase):
    """A copied checkout whose `analytics-db/` holds the script under test."""

    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.analytics_db = support.copy_analytics_db(self.root / _CHECKOUT)


class LogCopyTest(_CopiedScript):
    """`copy-logs` copies a stopped log directory whole, rotations and cron
    output included, keeping each file's bytes and mode, and proves the copy
    against a manifest it writes outside both directories; one holding no
    files copies with an empty manifest. A copy that could
    mix fresh writes in, even under a file named by a newline, land inside the
    checkout, drop a link, or carry the database's own tree refuses before it
    writes anything.
    """

    def setUp(self) -> None:
        super().setUp()
        self.source = self.root / _CHECKOUT / _LOGS
        for relative, logged in _LOG_TREE.items():
            (self.source / relative).parent.mkdir(parents=True, exist_ok=True)
            (self.source / relative).write_bytes(logged)
        (self.source / "analytics.jsonl").chmod(_SHARED_LOG)
        self.destination = self.root / "state" / _LOGS
        self.destination.mkdir(parents=True)

    def test_a_log_tree_is_copied_with_checksums(self) -> None:
        manifest = self.root / "logs.sha256"
        copied = support.run_script(
            self.analytics_db, _COPY_LOGS, str(self.source), str(self.destination), str(manifest),
        )
        self.assertEqual(copied.returncode, 0, copied.stderr)
        self.assertEqual(_tree(self.destination), _tree(self.source))
        self.assertEqual(_listed(manifest), _LISTING)

    def test_a_copy_that_could_mix_files_is_refused(self) -> None:
        cases = (
            (self.destination, self.destination / "orchestrator.log", "is not empty"),
            (self.destination, self.destination / "\n", "is not empty"),
            (self.root / _CHECKOUT / "external-logs", self.source / "extra.log", _IN_CHECKOUT),
            (self.destination, self.source / "trajectories.jsonl", "other than files and directories"),
        )
        for destination, planted, refusal in cases:
            with self.subTest(refusal, planted=planted.name):
                refused = self._copy_beside(planted, destination)
                self.assertEqual(refused.returncode, _REFUSED)
                self.assertIn(refusal, refused.stderr)
                self.assertEqual(list(self.destination.iterdir()), [])

    def test_an_empty_log_directory_copies(self) -> None:
        archives = self.source.parent / "archives"
        archives.mkdir()
        manifest = self.root / "archives.sha256"
        copied = support.run_script(
            self.analytics_db, _COPY_LOGS, str(archives), str(self.destination), str(manifest),
        )
        self.assertEqual(copied.returncode, 0, copied.stderr)
        self.assertEqual(list(self.destination.iterdir()), [])
        self.assertEqual(manifest.read_bytes(), b"")

    def test_a_database_tree_is_never_a_log_source(self) -> None:
        manifest = self.root / "logs.sha256"
        for source in (self.root / _CHECKOUT, self.analytics_db / "init"):
            with self.subTest(source.name):
                refused = support.run_script(
                    self.analytics_db, _COPY_LOGS, str(source), str(self.destination), str(manifest),
                )
                self.assertEqual(refused.returncode, _REFUSED, refused.stderr)
                self.assertIn("overlaps analytics-db", refused.stderr)
                self.assertEqual(list(self.destination.iterdir()), [])
                self.assertFalse(manifest.exists())

    def _copy_beside(self, planted: Path, destination: Path) -> subprocess.CompletedProcess[str]:
        """Copy with `planted` in place -- a fresh write where the copy goes, or
        a link where it comes from -- and show the refusal wrote no manifest.
        """
        if planted.name == "trajectories.jsonl":
            planted.symlink_to(self.root / "elsewhere.jsonl")
        else:
            planted.write_bytes(b"fresh write\n")
        with tempfile.TemporaryDirectory() as evidence:
            refused = support.run_script(
                self.analytics_db, _COPY_LOGS, str(self.source), str(destination), f"{evidence}/logs.sha256",
            )
            self.assertEqual(list(Path(evidence).iterdir()), [])
        planted.unlink()
        return refused


class CheckoutPathRefusalTest(_CopiedScript):
    """Backups, restored data directories, and evidence are refused inside the
    checkout and on relative paths, before any container is asked anything.
    """

    def test_paths_in_the_checkout_are_refused(self) -> None:
        for arguments, refusal in self._refusals():
            with self.subTest(arguments[0]):
                refused = support.run_script(self.analytics_db, *arguments)
                self.assertEqual(refused.returncode, _REFUSED, refused.stderr)
                self.assertIn(refusal, refused.stderr)
        self.assertEqual(
            sorted(path.name for path in self.analytics_db.iterdir()),
            [".env.example", "compose.yml", "init", "storage-migration.sh"],
        )

    def _refusals(self) -> tuple[_Refusal, ...]:
        """Each command given a path in the checkout or a relative one, and what it says."""
        inside = str(self.analytics_db / "data")
        backups = str(self.root / "backups")
        return (
            (("backup", _NEVER_STARTED, str(self.root / _CHECKOUT / "backups")), _IN_CHECKOUT),
            (("restore", support.IMAGE, inside, backups, _NEVER_STARTED, "5432"), _IN_CHECKOUT),
            (("restore", support.IMAGE, "postgres", backups, _NEVER_STARTED, "5432"), "must be an absolute path"),
            (("compare", _NEVER_STARTED, _NEVER_STARTED, str(self.root / _CHECKOUT / "evidence")), _IN_CHECKOUT),
            (("check-service", _NEVER_STARTED, inside), _IN_CHECKOUT),
        )


@unittest.skipIf(os.geteuid() == 0, "root lists every directory, so none is unlistable")
class UnlistableDirectoryTest(_CopiedScript):
    """A directory the operator cannot list may hold a cluster or logs, so
    `restore` and `copy-logs` refuse it as they refuse an occupied one. The
    restore stops there, ahead of its checksum check and any container: the
    backup given has no checksums, so a restore that went on would fail on
    them instead.
    """

    def setUp(self) -> None:
        super().setUp()
        self.logs = self.root / _LOGS
        self.logs.mkdir()
        self.occupied = self.root / "occupied"
        self.occupied.mkdir()
        (self.occupied / "PG_VERSION").write_text("16\n", encoding="utf-8")
        self.occupied.chmod(_UNLISTABLE)
        self.addCleanup(self.occupied.chmod, _OWNER_ONLY)

    def test_an_unlistable_directory_is_refused(self) -> None:
        occupied = str(self.occupied)
        manifest = self.root / "logs.sha256"
        cases = (
            ("restore", support.IMAGE, occupied, str(self.root), _NEVER_STARTED, "5432"),
            (_COPY_LOGS, str(self.logs), occupied, str(manifest)),
        )
        for arguments in cases:
            with self.subTest(arguments[0]):
                refused = support.run_script(self.analytics_db, *arguments)
                self.assertEqual(refused.returncode, _REFUSED, refused.stderr)
                self.assertIn("cannot be listed, so it may not be empty", refused.stderr)
        self.assertFalse(manifest.exists())


if __name__ == "__main__":
    unittest.main()
