# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A logical backup restores into external storage and takes over the service.

The rehearsal in `analytics_restore_test_support.py` runs once for the class,
against disposable data a copied Compose file initializes in a temporary
directory, and the test reads what each step answered in turn. It needs a
daemon with the image already pulled, and otherwise skips; it never pulls an
image, publishes a port off the loopback interface, or names the operator's
container.
"""
from __future__ import annotations

import stat
import tempfile
import unittest
from pathlib import Path

from orchestrator.observability.analytics.query.connection_cache import close_thread_local_connection
from tests.repository import analytics_db_test_support as support
from tests.repository.analytics_restore_test_support import RECORDS, Migration, Rehearsal

_OWNER_ONLY = 0o600
_LARGE_OBJECT = r"(?m)^large_object\|\d+\|orchestrator\|\|[0-9a-f]{32}$"
_REFUSED = 1
# Both sides of the one table whose row changed, at the same count.
_CHANGED_ROW = r"(?m)^-rows\|public\.metrics\|1\|[0-9a-f]{32}\n\+rows\|public\.metrics\|1\|[0-9a-f]{32}$"
_BACKUP = (
    "SHA256SUMS", "bootstrap-role", "databases", "globals.sql", "orchestrator_analytics.dump", "server-version-num",
)


@unittest.skipUnless(support.DOCKER, support.DAEMON_SKIP)
class RestoreRehearsalTest(unittest.TestCase):
    rehearsal: Rehearsal
    source_dir: Path

    @classmethod
    def setUpClass(cls) -> None:
        if not support.docker_answers("image", "inspect", support.IMAGE):
            raise unittest.SkipTest(support.DAEMON_SKIP)
        scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(scratch.cleanup)
        cls.addClassCleanup(close_thread_local_connection)
        cls.source_dir = Path(scratch.name) / "state" / "postgres-source"
        cls.rehearsal = Rehearsal()
        Migration(Path(scratch.name), cls.rehearsal, cls.addClassCleanup).run()

    def test_a_restored_copy_takes_over(self) -> None:
        """The copy matches the source, the recreated service takes a fresh
        write the old database lacks, a log replay brings the old directory,
        started again as a rollback starts it, back level, and one changed
        field after that, in a column named `t`'s table, differs.
        """
        for step, check in (
            ("inventory and backup", self._inventory_and_backup_hide_the_password),
            ("restored copy", self._restored_copy_matches_the_source),
            ("recreated service", self._recreated_service_takes_fresh_writes),
            ("rollback replay", self._log_replay_reconciles_the_old_database),
            ("changed field", self._a_changed_field_differs),
        ):
            with self.subTest(step=step):
                check()

    def _inventory_and_backup_hide_the_password(self) -> None:
        inventory = self.rehearsal.inventory
        self.assertEqual(inventory.returncode, 0, inventory.stderr)
        self.assertIn("server_version\t16.", inventory.stdout)
        self.assertIn(f"mount\tbind {self.source_dir} -> /var/lib/postgresql/data rw=true", inventory.stdout)
        self.assertNotIn(support.PASSWORD, inventory.stdout + inventory.stderr)
        backup = {
            path.name: stat.S_IMODE(path.stat().st_mode)
            for path in self.rehearsal.backup.iterdir()
        }
        self.assertEqual(backup, dict.fromkeys(_BACKUP, _OWNER_ONLY))

    def _restored_copy_matches_the_source(self) -> None:
        compared = self.rehearsal.compared
        self.assertEqual(compared.returncode, 0, compared.stderr)
        evidence = self.source_dir.parent / "evidence" / "source.fingerprint"
        self.assertRegex(evidence.read_text(encoding="utf-8"), _LARGE_OBJECT)
        replayed = self.rehearsal.replayed
        self.assertEqual((replayed.inserted, replayed.skipped_duplicate), (0, len(RECORDS)))
        source_summary, destination_summary = self.rehearsal.summaries
        self.assertEqual(destination_summary, source_summary)
        self.assertEqual(source_summary.total_events, len(RECORDS))

    def _recreated_service_takes_fresh_writes(self) -> None:
        checked = self.rehearsal.checked
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertEqual(self.rehearsal.fresh.inserted, 1)
        stale = self.rehearsal.stale
        self.assertEqual(stale.returncode, _REFUSED, stale.stdout)
        self.assertIn("differs from the source", stale.stderr)

    def _log_replay_reconciles_the_old_database(self) -> None:
        reconciled = self.rehearsal.reconciled
        self.assertEqual(reconciled.returncode, 0, reconciled.stderr)

    def _a_changed_field_differs(self) -> None:
        altered = self.rehearsal.altered
        self.assertEqual(altered.returncode, _REFUSED, altered.stdout)
        diff = self.source_dir.parent / "evidence-altered" / "fingerprint.diff"
        self.assertRegex(diff.read_text(encoding="utf-8"), _CHANGED_ROW)


if __name__ == "__main__":
    unittest.main()
