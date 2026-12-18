# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Moving one repository's host records between worktree roots with docker/deployment.sh transfer-records.

A worktree-root change, the host's root to a container's or back, moves the
records the orchestrator keeps for a repository under `.issue-writer-claims/`,
the writer claims and quota retirements named for its numeric GitHub id. The
transfer leaves the new root holding exactly the old root's records of that
repository, contents and times kept, and drops the new root's older ones of it,
those sharing a name with the old root's replaced by them, naming each older
quota retirement it removes, rather than replaces, that still owed one, while
another repository's records, one whose id merely starts the same included,
stay where they are; both roots' records of it, an older one the transfer
replaces included, are copied to the backup directory first, and a transfer
back restores the first root. Each
record is copied under a name the transfer makes, so a link standing at a name
it might have used leads it into no other record. It is refused, leaving every
record as it was, though taking the roots' locks may create the lock file in
either, while a process holds either root's artifact lock, as a poller does for
its whole run where it can open and lock it, or one of the repository's
records, as a poller holds an issue's writer claim while it writes the issue,
when the old root holds none of the repository's records while the new one
does, or the new root's newest was modified in a later whole second than the
old root's newest, the two compared at one-second precision, when those times
cannot be read, when either namespace cannot be listed and changed, when an
argument or a record is not what it should be, an argument whose directory
cannot be resolved, a backup inside the old root among them, given through a
link to a directory whose name ends in a newline too, and a claim kept
aside under another suffix, which would otherwise count as a current record,
included, and when either root's lock is a link, before opening it creates
whatever the link names, another repository's record included, or a journal is
a link or a FIFO, before reading it would wait for a writer. One interrupted
while it removes the old root's records leaves its journal in both roots, and a
retry, or a transfer from the partly emptied old root to a third, is refused,
leaving every record as it was, while the journal is there, so no record it
moved is taken for an older one; with both roots restored from the backup and
the journals deleted, the retry moves the records. One that cannot sync the
filesystem holding its backup, or the new root itself, which holds a namespace
it just made, stops before copying or removing a record.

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
# The new root's older claim and quota retirement under names the old root's records share, and what each holds.
_REPLACED = (_CLAIM, _RETIREMENT)
_OLDER = "synthetic older record\n"
_OF_REPOSITORY = "repo-101-"
# A claim kept aside under another suffix, which is no current record.
_KEPT_ASIDE = "repo-101-issue-1.lock.bak"
# Records of other repositories, the first with an id 101 only starts.
_OTHERS_FROM = ("repo-1011-issue-3.lock", "repo-202-issue-9.lock")
_OTHER_TO = "repo-303-issue-4.lock"
_MOVED = (_CLAIM, _RETIRED_CLAIM, _RETIREMENT)
_FLOCK_SKIP = "util-linux's flock is required to transfer host records"
_IRREGULAR = "repo-101-issue-5.lock"
_UNLISTABLE = 0o300
# Each lock a poller can hold over the transfer, under the test's root, and how: a root's shared, a claim alone;
# and what the refusal says of the one held.
_HELD_SAID = " is held, or cannot be locked: stop every poller"
_HELD = (
    (f"{_FROM}/{_LOCK}", fcntl.LOCK_SH),
    (f"{_TO}/{_LOCK}", fcntl.LOCK_SH),
    (f"{_FROM}/{_CLAIMS}/{_CLAIM}", fcntl.LOCK_EX),
    (f"{_TO}/{_CLAIMS}/{_STALE}", fcntl.LOCK_EX),
)
# An `rm` that, given more than one file, removes the first and fails.
_FAILING_RM = """#!/bin/sh
if [ "$#" -gt 3 ]; then
    REAL -f -- "$3"
    exit 1
fi
exec REAL "$@"
"""
# A `sync` that fails where it is asked to sync a path the shell pattern TARGET matches.
_FAILING_SYNC = """#!/bin/sh
for path; do
    case "$path" in TARGET) exit 1 ;; esac
done
exec REAL "$@"
"""
# A `realpath` that cannot resolve a directory named `nested`, a backup inside the old root given as one, and what the
# refusal of it says.
_FAILING_REALPATH = """#!/bin/sh
if [ "$1" = -e ]; then
    case "$3" in */nested) echo "realpath: Input/output error" >&2; exit 1 ;; esac
fi
exec REAL "$@"
"""
_INSIDE_FROM = (_FROM, _TO, _ID, "{root}/host-root/nested")
_UNRESOLVED = "FROM, TO, or BACKUP could not be resolved to the directory it names; nothing moved."
# A `stat` that cannot read a time.
_FAILING_STAT = "#!/bin/sh\nexit 1\n"
_UNREAD = "when the records of repository 101 were last modified could not be read; nothing moved."
# Another repository's quota retirement, which a lock linked to it would create where it is opened; each lock and
# journal a link there stands in for, under the test's root; and what the refusal of one says.
_UNRELATED = "repo-202-issue-9.quota-retirement"
_JOURNAL = ".transfer-repo-101"
_IRREGULAR_SAID = " is a link or not a regular file"
_IRREGULAR_AT = (
    f"{_FROM}/{_LOCK}",
    f"{_TO}/{_LOCK}",
    f"{_FROM}/{_CLAIMS}/{_JOURNAL}",
    f"{_TO}/{_CLAIMS}/{_JOURNAL}",
)
_RECORD = "repo-"
# Where a failing sync stops the transfer: the backup's filesystem, or the new root itself, which holds the namespace
# the transfer made; with `{root}` the temporary root, and what its refusal says.
_UNSYNCED = (
    ("{root}/backups/host-records-repo-101-*", "syncing the filesystem holding {root}/backups/host-records-repo-101-"),
    ("{root}/container-root", "syncing the journals, {root}/container-root, and its namespace failed; nothing was"),
)
_UNSETTLED = (
    "unsettled quota retirement(s) repo-101-issue-7.quota-retirement did not read {{}}: what each owed is in"
    " {backups}/{kept}/to."
)
# A root given through a link to a directory whose name ends in a newline, which `realpath` prints and a command
# substitution drops, with a backup inside it.
_ENDS_IN_NEWLINE = "current\n"
_THROUGH_LINK = ("{root}/linked", _TO, _ID, "{root}/linked/backups")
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
    (_THROUGH_LINK, "BACKUP {root}/linked/backups is inside the worktree root {root}/linked."),
)


def _listing(root: Path, prefix: str = "", namespace: str = _CLAIMS) -> dict[str, str]:
    """The entries in `root`'s `namespace` named from `prefix`, each record with what it holds, any other with
    ``""``."""
    listed = {}
    directory = root / namespace
    entries = directory.iterdir() if directory.is_dir() else ()
    for entry in entries:
        held = entry.read_text(encoding=support.ENCODING) if entry.is_file() else ""
        if entry.name.startswith(prefix):
            listed[entry.name] = held
    return listed


def _names(directory: Path) -> list[str]:
    """The names in `directory`, sorted."""
    return sorted(entry.name for entry in directory.iterdir())


def _record(root: Path, name: str, when: int, held: str = "") -> None:
    """Write the record `name` in `root`'s namespace, holding `held` or a line naming it, last modified at `when`."""
    namespace = root / _CLAIMS
    namespace.mkdir(mode=_PRIVATE, exist_ok=True)
    path = namespace / name
    path.write_text(held or f"synthetic {name}\n", encoding=support.ENCODING)
    os.utime(path, (when, when))


def _restore_from_backup(root: Path) -> None:
    """Make both roots' records of the repository under `root` the backup's copies again, and delete the journals."""
    kept = next((root / _BACKUP).iterdir())
    for name, side in ((_FROM, "from"), (_TO, "to")):
        namespace = root / name / _CLAIMS
        for record in namespace.glob("repo-101-*"):
            record.unlink()
        shutil.copytree(kept / side, namespace, dirs_exist_ok=True)
        (namespace / _JOURNAL).unlink()


@unittest.skipUnless(shutil.which("flock"), _FLOCK_SKIP)
class _TransferCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.source = self.root / _FROM
        self.target = self.root / _TO
        self.backups = self.root / _BACKUP
        self.third = self.root / "third-root"
        nested = (self.source / "nested", self.target / "kept")
        for directory in (*nested, self.backups, self.third):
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

    def stand_in(self, name: str, script: str) -> None:
        """Put `script`, with REAL the real `name`, ahead of the real `name` on the transfer's PATH."""
        directory = Path(self.enterContext(TemporaryDirectory()))
        real = shutil.which(name) or f"/bin/{name}"
        fake = directory / name
        fake.write_text(script.replace("REAL", real), encoding=support.ENCODING)
        fake.chmod(_PRIVATE)
        self.search_path = f"{directory}{os.pathsep}{os.environ['PATH']}"

    def snapshot(self) -> tuple:
        """Both roots' records and the backups made."""
        return _listing(self.source), _listing(self.target), _names(self.backups)

    def assert_refused(self, ran: subprocess.CompletedProcess[str], said: str, before: tuple) -> None:
        """`ran` was refused saying `said`, and left both roots and the backups as `before`."""
        self.assertEqual(ran.returncode, _REFUSED, ran.stdout)
        self.assertIn(self.path_of(said), ran.stderr)
        self.assertEqual(self.snapshot(), before)

    def assert_backed_up(self, source: dict[str, str], target: dict[str, str]) -> None:
        """One backup holds the repository's records as the old root held them, `source`, and the new one, `target`,
        and the roots they were in."""
        backups = _names(self.backups)
        self.assertEqual(len(backups), 1)
        self.assertTrue(backups[0].startswith("host-records-repo-101-"), backups)
        kept = self.backups / backups[0]
        self.assertEqual(_listing(kept, namespace="from"), source)
        self.assertEqual(_listing(kept, namespace="to"), target)
        roots = (kept / "roots").read_text(encoding=support.ENCODING)
        self.assertEqual(roots, f"from={self.source}\nto={self.target}\n")


class TransferTest(_TransferCase):
    def test_new_root_holds_the_records_backed_up(self) -> None:
        for name in _REPLACED:
            _record(self.target, name, _EARLIER, _OLDER)
        source = _listing(self.source, _OF_REPOSITORY)
        target = _listing(self.target, _OF_REPOSITORY)
        expected = source | {_OTHER_TO: _listing(self.target)[_OTHER_TO]}
        ran = self.transfer(*_FORWARD)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assert_moved(expected, ran.stdout)
        self.assert_backed_up(source, target)

    def assert_moved(self, expected: dict[str, str], said: str) -> None:
        """The new root holds `expected` alone, times kept, the old one only other repositories' records."""
        self.assertEqual(_listing(self.target), expected)
        self.assertEqual(sorted(_listing(self.source)), sorted(_OTHERS_FROM))
        namespace = self.target / _CLAIMS
        times = {(namespace / name).stat().st_mtime for name in _MOVED}
        self.assertEqual(times, {_LATER}, "each record keeps its time")
        self.assertIn("moved 3 record(s) of repository 101, 1 quota retirement(s) among them", said)
        self.assertIn("removed 1 older record(s)", said)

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
        self.stand_in("rm", _FAILING_RM)
        self.assertEqual(self.transfer(*_FORWARD).returncode, _REFUSED, "the removal from the old root failed")
        self.search_path = os.environ["PATH"]
        before = self.snapshot()
        said = f"repository 101 did not finish, and {self.target}/{_CLAIMS}/{_JOURNAL} records it"
        self.assert_refused(self.transfer(*_FORWARD), said, before)
        self.assertLessEqual(set(_MOVED), set(_listing(self.target)), "every record it moved is kept")
        said = f"repository 101 did not finish, and {self.source}/{_CLAIMS}/{_JOURNAL} records it"
        elsewhere = self.transfer(_FROM, str(self.third), _ID, _BACKUP)
        self.assert_refused(elsewhere, said, before)
        self.assertEqual(_listing(self.third), {}, "the partly emptied old root moves nowhere else")
        _restore_from_backup(self.root)
        retried = self.transfer(*_FORWARD)
        self.assertEqual(retried.returncode, 0, retried.stderr)
        self.assertCountEqual(_listing(self.target), (*_MOVED, _OTHER_TO))

    def test_link_at_a_temporary_name_is_left_alone(self) -> None:
        link = self.root / _TO / _CLAIMS / f".{_CLAIM}.transfer"
        other_record = link.with_name(_OTHER_TO)
        other = other_record.read_text(encoding=support.ENCODING)
        link.symlink_to(_OTHER_TO)
        ran = self.transfer(*_FORWARD)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        written = other_record.read_text(encoding=support.ENCODING)
        self.assertEqual(written, other, "another repository's record is not written")
        self.assertFalse(link.with_name(_CLAIM).is_symlink())
        self.assertEqual(_listing(self.target, _RECORD)[_CLAIM], f"synthetic {_CLAIM}\n")

    def test_unrecorded_repository_moves_nothing(self) -> None:
        ran = self.transfer(_FROM, _TO, "999", _BACKUP)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertIn("holds a record of repository 999; nothing moved.", ran.stdout)
        self.assertEqual(_names(self.backups), [])


class RefusalTest(_TransferCase):
    def test_refused_while_a_poller_holds_a_lock(self) -> None:
        before = self.snapshot()
        for relative, taken in _HELD:
            with self.subTest(held=relative):
                with (self.root / relative).open("a", encoding=support.ENCODING) as presence:
                    fcntl.flock(presence, taken)
                    ran = self.transfer(*_FORWARD)
                self.assert_refused(ran, f"{{root}}/{relative}{_HELD_SAID}", before)

    def test_refused_over_newer_unread_or_no_records(self) -> None:
        before = self.snapshot()
        self.assert_refused(self.transfer(*_BACK), "holds a record of repository 101 newer", before)
        self.stand_in("stat", _FAILING_STAT)
        self.assert_refused(self.transfer(*_FORWARD), _UNREAD, before)
        for name in _MOVED:
            (self.source / _CLAIMS / name).unlink()
        before = self.snapshot()
        self.assert_refused(self.transfer(*_FORWARD), "holds no record of repository 101", before)
        _record(self.source, _KEPT_ASIDE, _LATER)
        _record(self.target, _RETIREMENT, _EARLIER)
        before = self.snapshot()
        self.assert_refused(self.transfer(*_FORWARD), f"{_KEPT_ASIDE} is named as no record of repository 101", before)

    def test_irregular_lock_or_journal_is_refused(self) -> None:
        for relative in _IRREGULAR_AT:
            with self.subTest(entry=relative):
                entry = self.root / relative
                entry.unlink(missing_ok=True)
                entry.symlink_to(self.source / _CLAIMS / _UNRELATED)
                before = self.snapshot()
                self.assert_refused(self.transfer(*_FORWARD), f"{entry}{_IRREGULAR_SAID}", before)
                entry.unlink()
        fifo = self.root / _TO / _CLAIMS / _JOURNAL
        os.mkfifo(fifo)
        before = self.snapshot()
        self.assert_refused(self.transfer(*_FORWARD), f"{fifo}{_IRREGULAR_SAID}", before)

    def test_failed_sync_keeps_the_source(self) -> None:
        shutil.rmtree(self.target / _CLAIMS)
        before = _listing(self.source, _RECORD)
        for unsynced, said in _UNSYNCED:
            with self.subTest(unsynced=unsynced):
                self.stand_in("sync", _FAILING_SYNC.replace("TARGET", self.path_of(unsynced)))
                ran = self.transfer(*_FORWARD)
                self.assertEqual(ran.returncode, _REFUSED, ran.stdout)
                self.assertIn(self.path_of(said), ran.stderr)
                self.assertEqual(_listing(self.source, _RECORD), before)
                self.assertEqual(_listing(self.target, _RECORD), {}, "nothing is copied")
                for root in (self.source, self.target):
                    (root / _CLAIMS / _JOURNAL).unlink(missing_ok=True)

    def test_unusable_arguments_are_refused(self) -> None:
        hidden = self.root / _ENDS_IN_NEWLINE
        (hidden / _BACKUP).mkdir(parents=True)
        _record(hidden, _CLAIM, _LATER)
        (self.root / "linked").symlink_to(hidden, target_is_directory=True)
        held = _listing(hidden)
        for arguments, said in _BAD_ARGUMENTS:
            with self.subTest(arguments=arguments):
                self.assert_refused(self.transfer(*arguments), said, self.snapshot())
        self.assertEqual(_listing(hidden), held, "the records behind the link stay")
        short = self.transfer(_FROM, _TO, _ID)
        self.assertEqual(short.returncode, _USAGE, short.stderr)
        self.stand_in("realpath", _FAILING_REALPATH)
        self.assert_refused(self.transfer(*_INSIDE_FROM), _UNRESOLVED, self.snapshot())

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
