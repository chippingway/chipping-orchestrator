# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Moving one repository's host records between worktree roots with docker/deployment.sh transfer-records.

A worktree-root change, the host's root to a container's or back, moves the
records the orchestrator keeps for a repository under `.issue-writer-claims/`,
the writer claims and quota retirements named for its numeric GitHub id. The
transfer leaves the new root holding exactly the old root's records of that
repository, contents and times kept, and drops the new root's older ones of it,
naming each older quota retirement that still owed one, while another
repository's records, one whose id merely starts the same included, stay where
they are; both roots' records of it are copied to the backup directory first,
and a transfer back restores the first root. It is refused, leaving every record
as it was, though taking the roots' locks may create the lock file in either,
while a process holds either root's artifact lock, as a poller does for its
whole run where it can open and lock it, when the old root holds none of the
repository's records while the new one does, or the new root's newest was
modified in a later whole second than the old root's newest, the two compared at
one-second precision, when either namespace cannot be listed and changed, and
when an argument or a record is not what it should be. One interrupted while it
removes the old root's records leaves its journal in the new root, and a retry
is refused, leaving every record as it was, while the journal is there, so no
record it moved is taken for an older one; with both roots restored from the
backup and the journal deleted, the retry moves the records. One that cannot
sync the new root, which holds a namespace it just made, stops before copying or
removing a record.

The script runs on the host with bash and util-linux's flock alone.
"""
from __future__ import annotations

import fcntl
import os
import shutil
import stat
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.repository import deployment_test_support as support

_SCRIPT = support.DOCKER_DIR / "deployment.sh"
_TRANSFER = "transfer-records"
_CLAIMS = ".issue-writer-claims"
_LOCK = ".artifact-maintenance.lock"
_ID = "101"
_FROM = "host-root"
_TO = "container-root"
_BACKUP = "backups"
_FORWARD = (_FROM, _TO, _ID, _BACKUP)
_BACK = (_TO, _FROM, _ID, _BACKUP)
_PRIVATE = 0o700
_REFUSED = 1
_USAGE = 2
_EARLIER = 1_000_000_000
_LATER = 2_000_000_000
_CLAIM = "repo-101-issue-1.lock"
_RETIRED_CLAIM = "repo-101-issue-2.lock"
_RETIREMENT = "repo-101-issue-2.quota-retirement"
_STALE = "repo-101-issue-7.lock"
# Records of other repositories, the first with an id 101 only starts.
_OTHERS_FROM = ("repo-1011-issue-3.lock", "repo-202-issue-9.lock")
_OTHER_TO = "repo-303-issue-4.lock"
_MOVED = (_CLAIM, _RETIRED_CLAIM, _RETIREMENT)
_FLOCK_SKIP = "util-linux's flock is required to transfer host records"
_IRREGULAR = "repo-101-issue-5.lock"
_UNLISTABLE = 0o300
# An `rm` that, given more than one file, removes the first and fails.
_FAILING_RM = """#!/bin/sh
if [ "$#" -gt 3 ]; then
    REAL -f -- "$3"
    exit 1
fi
exec REAL "$@"
"""
# A `sync` that fails where it is asked to sync the directory TARGET itself.
_FAILING_SYNC = """#!/bin/sh
for path; do
    [ "$path" != "TARGET" ] || exit 1
done
exec REAL "$@"
"""
_UNSETTLED = (
    "unsettled quota retirement(s) repo-101-issue-7.quota-retirement did not read {{}}: what each owed is in"
    " {backups}/{kept}/to."
)
# What a transfer is given, with `{root}` the temporary root, and what its refusal says.
_BAD_ARGUMENTS = (
    ((_FROM, _TO, "abc", _BACKUP), 'REPOSITORY_ID "abc" is not a numeric GitHub repository id.'),
    ((_FROM, _TO, "0", _BACKUP), 'REPOSITORY_ID "0" is not a numeric GitHub repository id.'),
    (("relative", _TO, _ID, _BACKUP), 'FROM "relative" is not an absolute, normalized path'),
    (("{root}/absent", _TO, _ID, _BACKUP), 'FROM "{root}/absent" is not an absolute, normalized path'),
    (("{root}/host-root/", _TO, _ID, _BACKUP), 'FROM "{root}/host-root/" is not an absolute, normalized path'),
    ((_FROM, _FROM, _ID, _BACKUP), "FROM {root}/host-root and TO {root}/host-root overlap."),
    ((_FROM, "{root}/host-root/nested", _ID, _BACKUP), "and TO {root}/host-root/nested overlap."),
    ((_FROM, _TO, _ID, "{root}/container-root/kept"), "BACKUP {root}/container-root/kept is inside the worktree"),
)


def _listing(root: Path) -> dict[str, str]:
    """The entries in `root`'s namespace, each record with what it holds, any other entry with an empty name."""
    listed = {}
    namespace = root / _CLAIMS
    entries = namespace.iterdir() if namespace.is_dir() else ()
    for entry in entries:
        held = entry.read_text(encoding=support.ENCODING) if entry.is_file() else ""
        listed[entry.name] = held
    return listed


def _names(directory: Path) -> list[str]:
    """The names in `directory`, sorted."""
    return sorted(entry.name for entry in directory.iterdir())


def _record(root: Path, name: str, when: int) -> None:
    """Write the record `name` in `root`'s namespace, last modified at `when`."""
    namespace = root / _CLAIMS
    namespace.mkdir(mode=_PRIVATE, exist_ok=True)
    path = namespace / name
    path.write_text(f"synthetic {name}\n", encoding=support.ENCODING)
    os.utime(path, (when, when))


@unittest.skipUnless(shutil.which("flock"), _FLOCK_SKIP)
def _restore_from_backup(root: Path) -> None:
    """Make both roots' records of the repository under `root` the backup's copies again, and delete the journal."""
    kept = next((root / _BACKUP).iterdir())
    for name, side in ((_FROM, "from"), (_TO, "to")):
        namespace = root / name / _CLAIMS
        for record in namespace.glob("repo-101-*"):
            record.unlink()
        shutil.copytree(kept / side, namespace, dirs_exist_ok=True)
    (root / _TO / _CLAIMS / ".transfer-repo-101").unlink()


class _TransferCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.source = self.root / _FROM
        self.target = self.root / _TO
        self.backups = self.root / _BACKUP
        nested = (self.source / "nested", self.target / "kept")
        for directory in (*nested, self.backups):
            directory.mkdir(parents=True)
        for name in (*_MOVED, *_OTHERS_FROM):
            _record(self.source, name, _LATER)
        _record(self.target, _STALE, _EARLIER)
        _record(self.target, _OTHER_TO, _EARLIER)
        self.search_path = os.environ["PATH"]

    def transfer(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        """Run the transfer with `arguments`, each a name under the root or a path with `{root}` in it."""
        given = [self.path_of(argument) for argument in arguments]
        environment = {"PATH": self.search_path, "HOME": str(self.root)}
        return subprocess.run(
            (str(_SCRIPT), _TRANSFER, *given), capture_output=True, text=True, check=False,
            timeout=support.TIMEOUT, env=environment, stdin=subprocess.DEVNULL,
        )

    def path_of(self, argument: str) -> str:
        """`argument` with the root in it, or the root's entry it names."""
        if argument in {_FROM, _TO, _BACKUP}:
            return str(self.root / argument)
        return argument.format(root=self.root)

    def snapshot(self) -> tuple:
        """Both roots' records and the backups made."""
        return _listing(self.source), _listing(self.target), _names(self.backups)

    def assert_refused(self, ran: subprocess.CompletedProcess[str], said: str, before: tuple) -> None:
        """`ran` was refused saying `said`, and left both roots and the backups as `before`."""
        self.assertEqual(ran.returncode, _REFUSED, ran.stdout)
        self.assertIn(self.path_of(said), ran.stderr)
        self.assertEqual(self.snapshot(), before)


class TransferTest(_TransferCase):
    def test_new_root_holds_the_records_backed_up(self) -> None:
        source = _listing(self.source)
        expected = {name: source[name] for name in _MOVED}
        expected[_OTHER_TO] = _listing(self.target)[_OTHER_TO]
        ran = self.transfer(*_FORWARD)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assert_moved(expected, ran.stdout)
        self.assert_backed_up()

    def assert_moved(self, expected: dict[str, str], said: str) -> None:
        """The new root holds `expected` alone, times kept, the old one only other repositories' records."""
        self.assertEqual(_listing(self.target), expected)
        self.assertEqual(sorted(_listing(self.source)), sorted(_OTHERS_FROM))
        namespace = self.target / _CLAIMS
        times = {(namespace / name).stat().st_mtime for name in _MOVED}
        self.assertEqual(times, {_LATER}, "each record keeps its time")
        self.assertIn("moved 3 record(s) of repository 101, 1 quota retirement(s) among them", said)
        self.assertIn("removed 1 older record(s)", said)

    def assert_backed_up(self) -> None:
        """One backup holds both roots' records of the repository as they were, and the roots they were in."""
        backups = _names(self.backups)
        self.assertEqual(len(backups), 1)
        self.assertTrue(backups[0].startswith("host-records-repo-101-"), backups)
        kept = self.backups / backups[0]
        self.assertEqual(_names(kept / "from"), sorted(_MOVED))
        self.assertEqual(_names(kept / "to"), [_STALE])
        roots = (kept / "roots").read_text(encoding=support.ENCODING)
        self.assertEqual(roots, f"from={self.source}\nto={self.target}\n")

    def test_transfer_back_restores_the_first_root(self) -> None:
        shutil.rmtree(self.target / _CLAIMS)
        before = _listing(self.source)
        for arguments in (_FORWARD, _BACK):
            ran = self.transfer(*arguments)
            self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual(_listing(self.source), before)
        self.assertEqual(_listing(self.target), {})
        made = (self.target / _CLAIMS).stat()
        self.assertEqual(stat.S_IMODE(made.st_mode), _PRIVATE)

    def test_unsettled_older_retirement_is_named(self) -> None:
        for issue, held in ((7, "synthetic owed retirement\n"), (8, "{}")):
            name = f"repo-101-issue-{issue}.quota-retirement"
            _record(self.target, name, _EARLIER)
            (self.target / _CLAIMS / name).write_text(held, encoding=support.ENCODING)
        ran = self.transfer(*_FORWARD)
        kept = _names(self.backups)[0]
        self.assertIn(_UNSETTLED.format(backups=self.backups, kept=kept), ran.stdout)
        self.assertNotIn("issue-8", ran.stdout)

    def test_interrupted_transfer_is_refused_on_retry(self) -> None:
        failing = Path(self.enterContext(TemporaryDirectory())) / "rm"
        real = shutil.which("rm") or "/bin/rm"
        failing.write_text(_FAILING_RM.replace("REAL", real), encoding=support.ENCODING)
        failing.chmod(_PRIVATE)
        self.search_path = f"{failing.parent}{os.pathsep}{self.search_path}"
        self.assertEqual(self.transfer(*_FORWARD).returncode, _REFUSED, "the removal from the old root failed")
        self.search_path = os.environ["PATH"]
        before = self.snapshot()
        said = f"repository 101 did not finish, and {self.target}/{_CLAIMS}/.transfer-repo-101 records it"
        self.assert_refused(self.transfer(*_FORWARD), said, before)
        self.assertLessEqual(set(_MOVED), set(_listing(self.target)), "every record it moved is kept")
        _restore_from_backup(self.root)
        retried = self.transfer(*_FORWARD)
        self.assertEqual(retried.returncode, 0, retried.stderr)
        self.assertCountEqual(_listing(self.target), (*_MOVED, _OTHER_TO))

    def test_unrecorded_repository_moves_nothing(self) -> None:
        ran = self.transfer(_FROM, _TO, "999", _BACKUP)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertIn("holds a record of repository 999; nothing moved.", ran.stdout)
        self.assertEqual(_names(self.backups), [])


class RefusalTest(_TransferCase):
    def test_refused_while_a_poller_holds_a_root(self) -> None:
        for held in (self.source, self.target):
            with self.subTest(held=held.name):
                before = self.snapshot()
                with (held / _LOCK).open("a", encoding=support.ENCODING) as presence:
                    fcntl.flock(presence, fcntl.LOCK_SH)
                    ran = self.transfer(*_FORWARD)
                said = f"{held}/{_LOCK} is held, or cannot be locked: stop every poller"
                self.assert_refused(ran, said, before)

    def test_refused_over_newer_or_unmatched_records(self) -> None:
        before = self.snapshot()
        self.assert_refused(self.transfer(*_BACK), "holds a record of repository 101 newer", before)
        for name in _MOVED:
            (self.source / _CLAIMS / name).unlink()
        before = self.snapshot()
        self.assert_refused(self.transfer(*_FORWARD), "holds no record of repository 101", before)

    def test_unsynced_new_namespace_keeps_the_source(self) -> None:
        shutil.rmtree(self.target / _CLAIMS)
        failing = Path(self.enterContext(TemporaryDirectory())) / "sync"
        real = shutil.which("sync") or "/bin/sync"
        script = _FAILING_SYNC.replace("REAL", real).replace("TARGET", str(self.target))
        failing.write_text(script, encoding=support.ENCODING)
        failing.chmod(_PRIVATE)
        self.search_path = f"{failing.parent}{os.pathsep}{self.search_path}"
        ran = self.transfer(*_FORWARD)
        self.assertEqual(ran.returncode, _REFUSED, ran.stdout)
        self.assertIn(f"syncing {self.target} and its namespace failed; nothing was copied", ran.stderr)
        self.assertCountEqual(_listing(self.source), (*_MOVED, *_OTHERS_FROM))

    def test_unusable_arguments_are_refused(self) -> None:
        for arguments, said in _BAD_ARGUMENTS:
            with self.subTest(arguments=arguments):
                self.assert_refused(self.transfer(*arguments), said, self.snapshot())
        short = self.transfer(_FROM, _TO, _ID)
        self.assertEqual(short.returncode, _USAGE, short.stderr)

    @unittest.skipIf(os.geteuid() == 0, "root lists a directory whatever its mode")
    def test_unlistable_namespace_is_refused(self) -> None:
        for root in (self.source, self.target):
            with self.subTest(root=root.name):
                namespace = root / _CLAIMS
                before = self.snapshot()
                namespace.chmod(_UNLISTABLE)
                ran = self.transfer(*_FORWARD)
                namespace.chmod(_PRIVATE)
                self.assert_refused(ran, f"{namespace} is not a directory", before)

    def test_unusual_namespaces_are_refused(self) -> None:
        irregular = self.source / _CLAIMS / _IRREGULAR
        irregular.mkdir()
        before = self.snapshot()
        self.assert_refused(self.transfer(*_FORWARD), f"{_IRREGULAR} is not a regular file", before)
        irregular.rmdir()
        shutil.rmtree(self.target / _CLAIMS)
        (self.target / _CLAIMS).symlink_to(self.source / "nested", target_is_directory=True)
        before = self.snapshot()
        self.assert_refused(self.transfer(*_FORWARD), f"{_CLAIMS} is a link", before)


if __name__ == "__main__":
    unittest.main()
