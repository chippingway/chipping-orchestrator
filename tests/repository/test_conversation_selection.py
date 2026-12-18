# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The operations runbook's conversation moves, run as written on disposable homes and a stand-in for Docker.

The selection looks only in the CLI homes there are, so a home with Claude
Code's conversations alone lists them, and finds a Claude Code conversation by
its transcript and an Antigravity one by its database, the files beside them
moving with them but never standing in for them. Each of those, and a Codex
rollout, counts only as a file or a link leading to one, never as a directory
or a link leading nowhere. The selection fails, removing the list, where no
home holds a conversation by an id, naming the id, where a Codex rollout's first
line names another session, naming both, and where a lookup fails, though a
later home's lookup succeeds, saying what `find` said. Each copy, into the home
volume and back out of it, moves the selected files, refuses after a failed
selection, copying nothing, and fails, unpacking nothing, where a selected file
cannot be read; a newer copy the home it lands in holds stays, and the
comparison shows it. A copy carries the file a link leads to, with that file's
time, so a link made after the older file it leads to displaces no newer copy,
and judges a link the home it lands in holds by the file it leads to,
unpacking through a link to a directory, so a newer file behind either stays,
in both directions. An Antigravity conversation crosses as one set: a
round trip through the volume first moves aside the files each home held of it,
so neither copy's database lands beside a stale write-ahead log, a copy into a
home whose directory of databases cannot be listed changes nothing there, and the
comparison passes after each copy and shows a file beside a database that only
one home holds; a log that is a link, to another of the conversation's files
that sorts before it, is set aside as a copy of that file before the file is,
so the displaced database keeps every turn, in both directions. A copy whose
lookup of the selected databases fails, rather than finding none, moves nothing
aside and unpacks nothing, in both directions.
It fails where both homes lack a conversation, or cannot read one, alike, and
where a home's settings move a CLI's home off the default one the commands
follow.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.repository import agent_bootstrap_test_support as support

_IDS_LINE = "ids='019a2b3c-first-id 7d4e5f60-second-id'"
_LIST_MADE = "list=$(mktemp)"
_SH_BLOCK = re.compile(r"^```sh\n(.*?)^```", re.MULTILINE | re.DOTALL)
# What marks each later block: the copy into the volume, and the selection and copy back out of it.
_INTO_VOLUME = '--files-from="$list"'
_SELECTED_IN_VOLUME = '-c "cd /home/agent && $selection"'
_OUT_OF_VOLUME = '--files-from=- < "$list"'
_RECEIVE = "receive='kept="
_SAME = "both homes hold the same conversations"
_COMPARE = f"echo \"{_SAME}\""
_ID = "019a2b3c-first-id"
_UNNAMED = "7d4e5f60-second-id"
_BOTH = f"{_ID} {_UNNAMED}"
_PROJECT = ".claude/projects/-srv-projects-api"
_CLAUDE = f"{_PROJECT}/{_ID}.jsonl"
_SECOND_CLAUDE = f"{_PROJECT}/{_UNNAMED}.jsonl"
_BESIDE = f"{_PROJECT}/{_ID}"
_SUBAGENT = f"{_BESIDE}/subagents/agent-a1.jsonl"
# A file in the home a transcript can be linked to, outside every directory the selection copies, and one inside.
_SAVED = "saved.jsonl"
_LINKED_TO = f"{_BESIDE}/main.jsonl"
_CODEX = f".codex/sessions/2026/01/02/rollout-2026-01-02T03-04-05-{_ID}.jsonl"
_DATABASE = f".gemini/antigravity-cli/conversations/{_ID}.db"
_WAL = f"{_DATABASE}-wal"
# What a conversation file starts with: the event a Codex rollout's first line is, carrying its session's id.
_FIRST_LINE = json.dumps({"type": "session_meta", "payload": {"id": _ID}})
_OPEN = 0o700
_NO_LIST = "no list is shown"
_NOTHING_COPIED = "nothing is copied"
_ROOT_READS = "root reads a file its mode closes"
_DENIED = "Permission denied"
_REPLACED = ".replaced-conversations.*"
# The orchestrator's settings in a home, and a Claude Code home they move off the default one.
_SETTINGS_FILE = ".config/chipping-orchestrator/.env"
_MOVED_HOME = "/home/agent/work-claude"
_BOTH_TURNS = "1 2\n"
# A Codex rollout filed under the first id whose first line names the second, and what the selection says of it.
_MISFILED = json.dumps({"type": "session_meta", "payload": {"id": _UNNAMED}})
_MISFILED_SAID = f"{_CODEX} names the session {_UNNAMED}, not {_ID}\n"
# What a home that a copy lands in already holds, written after the copy's source.
_NEWER = "newer turns\n"
_EARLIER = 1_000_000_000
# What tar says of a file it leaves for the newer one the home holds; when the newer files were written, and when the
# link to one was made; a newer file in a directory a link leads to, and the directory.
_KEPT_SAID = "is newer or same age"
_LATER = 1_500_000_000
_LONG_AGO = 900_000_000
_NEWER_BESIDE = "newer subagent turns\n"
_KEPT_FILE = f"{_PROJECT}/kept/main.jsonl"
# The transcript and the file beside it a link to a directory leads to, each with the newer contents it keeps.
_NEWER_BEHIND_LINKS = ((_CLAUDE, _NEWER), (_LINKED_TO, _NEWER_BESIDE))
_COPY_RAN = "the copy ran and kept the newer files"
_NEWER_STAY = "the newer files behind the links stay"
# What a home that a copy lands in already holds of a conversation, older than the copy, and a mode closing its listing.
_PREVIOUS = "previous database\n"
_UNLISTABLE = 0o300
_DATABASE_STAYS = "the database stays"
_NOTHING_ASIDE = "nothing is moved aside"
# A `grep` that fails to read its input, as one can, which the copies' lookup of the selected databases has to tell
# from a selection that names none.
_FAILING_GREP = 'grep() { echo "grep: Input/output error" >&2; return 2; }'
# The file each home's log links to, one of the conversation's own files, sorting before the log it holds.
_HELD_LOG = f"{_ID}.db-held"
# One copy: the home it leaves, the home it lands in, and the blocks that move it.
_Copy = tuple[Path, Path, tuple[str, ...]]
# Leaves an Antigravity database whose first turn lives only in its write-ahead log, as a CLI killed mid-run does.
_UNCHECKPOINTED = """
import os, sqlite3, sys
database = sqlite3.connect(sys.argv[1])
database.execute("PRAGMA journal_mode=WAL")
database.execute("CREATE TABLE history(turn)")
database.execute("PRAGMA wal_checkpoint(TRUNCATE)")
database.execute("INSERT INTO history VALUES(1)")
database.commit()
os._exit(0)
"""
# Writes the turns its arguments after the database name, closing the connection, and prints every turn it holds.
_TURNS = """
import sqlite3, sys
from contextlib import closing
with closing(sqlite3.connect(sys.argv[1])) as database:
    database.executemany("INSERT INTO history VALUES(?)", [(turn,) for turn in sys.argv[2:]])
    database.commit()
    print(*(turn for turn, in database.execute("SELECT turn FROM history")))
"""
_FAKE_DOCKER = r"""#!/bin/bash
# Stands in for `docker run` over the home volume, kept in the directory FAKE_VOLUME names: runs the entry point
# the arguments name on this host, the volume's mount point read as that directory.
shift
while [[ "$1" == -* ]]; do
    if [[ "$1" == --entrypoint ]]; then
        entrypoint=$2
    fi
    if [[ "$1" == --entrypoint || "$1" == --mount || "$1" == --network ]]; then
        shift
    fi
    shift
done
shift
exec "$entrypoint" "${@//\/home\/agent/$FAKE_VOLUME}"
"""


def _block(marker: str) -> str:
    """The runbook's `sh` block holding `marker`, as written."""
    text = support.RUNBOOK.read_text(encoding=support.ENCODING)
    return next(block for block in _SH_BLOCK.findall(text) if marker in block)


def _selection(ids: str, *, listed: bool = True) -> str:
    """The runbook's selection in the host's home over `ids`, through the look at its list.

    Not `listed`, its settings of `ids` and `selection` alone, which every later block reads.
    """
    block = _block(_IDS_LINE).replace(_IDS_LINE, f"ids='{ids}'")
    return block if listed else block.partition(_LIST_MADE)[0]


class _MoveCase(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(self.enterContext(TemporaryDirectory()))
        self.home = root / "home"
        self.volume = root / "volume"
        self.temporary = root / "tmp"
        fakes = root / "fakes"
        searched = os.environ["PATH"]
        for directory in (self.home, self.volume, self.temporary, fakes):
            directory.mkdir()
        (fakes / "docker").write_text(_FAKE_DOCKER, encoding=support.ENCODING)
        (fakes / "docker").chmod(_OPEN)
        self.settings = {
            "HOME": str(self.home),
            "TMPDIR": str(self.temporary),
            "FAKE_VOLUME": str(self.volume),
            "PATH": f"{fakes}{os.pathsep}{searched}",
        }
        self.compare = _block(_COMPARE)

    def conversation(self, relative: str, home: Path | None = None) -> None:
        """Give `home`, the host's by default, a conversation file at `relative`."""
        written = (home or self.home) / relative
        written.parent.mkdir(parents=True, exist_ok=True)
        written.write_text(_FIRST_LINE, encoding=support.ENCODING)

    def run_blocks(self, *blocks: str) -> subprocess.CompletedProcess[str]:
        """Run `blocks` one after another in one shell, as the operator pastes them."""
        return subprocess.run(
            ("bash", "-c", "\n".join(blocks)),
            capture_output=True, text=True, check=False, timeout=support.TIMEOUT, env=self.settings,
        )

    def copying_in(self, *later: str) -> subprocess.CompletedProcess[str]:
        """Select the first id's conversations in the host's home, copy them into the volume, then run `later`."""
        blocks = (_selection(_ID), _block(_RECEIVE), _block(_INTO_VOLUME))
        return self.run_blocks(*blocks, *later)

    def moving_back(self, ids: str) -> tuple[str, ...]:
        """The blocks moving the conversations `ids` name back to the host: `ids` and `selection` set, then those."""
        settings = _selection(ids, listed=False)
        return (settings, _block(_RECEIVE), _block(_SELECTED_IN_VOLUME), _block(_OUT_OF_VOLUME))

    def assert_compared(self, ran: subprocess.CompletedProcess[str]) -> None:
        """That `ran` copied and then found both homes holding the same conversations."""
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertTrue(ran.stdout.endswith(f"{_SAME}\n"), ran.stdout)

    def assert_unnamed(self, ran: subprocess.CompletedProcess[str], unnamed: str = _UNNAMED) -> None:
        """That `ran` failed on the id `unnamed`, which no conversation is named by, leaving no list."""
        self.assertNotEqual(ran.returncode, 0)
        self.assertIn(f"no conversation is named {unnamed}\n", ran.stderr)
        self.assertEqual(list(self.temporary.iterdir()), [], "no list is left")


class SelectionTest(_MoveCase):
    def test_claude_home_alone_lists_its_directory(self) -> None:
        self.conversation(_CLAUDE)
        self.conversation(_SUBAGENT)
        selected = self.run_blocks(_selection(_ID))
        self.assertEqual(selected.returncode, 0, selected.stderr)
        self.assertEqual(selected.stdout, f"{_CLAUDE}\n{_BESIDE}\n")

    def test_what_only_looks_like_one_is_unnamed(self) -> None:
        for directory in (_SUBAGENT, f"{_CLAUDE}/stray", f"{_DATABASE}/stray"):
            self.conversation(directory)
        rollout = self.home / _CODEX
        rollout.parent.mkdir(parents=True)
        rollout.symlink_to("missing.jsonl")
        selected = self.run_blocks(_selection(_ID))
        self.assertNotEqual(selected.returncode, 0)
        self.assertEqual(selected.stdout, "", _NO_LIST)
        self.assertEqual(selected.stderr, f"no conversation is named {_ID}\n")

    def test_database_brings_its_sidecars(self) -> None:
        self.conversation(_DATABASE)
        self.conversation(_WAL)
        selected = self.run_blocks(_selection(_ID))
        self.assertEqual(selected.returncode, 0, selected.stderr)
        self.assertCountEqual(selected.stdout.splitlines(), [_DATABASE, _WAL])

    def test_every_home_there_is_is_listed(self) -> None:
        self.conversation(_CLAUDE)
        self.conversation(_CODEX)
        selected = self.run_blocks(_selection(_ID))
        self.assertEqual(selected.returncode, 0, selected.stderr)
        self.assertEqual(selected.stdout.splitlines(), [_CODEX, _CLAUDE])

    def test_lone_sidecar_is_unnamed(self) -> None:
        self.conversation(_WAL)
        self.assert_unnamed(self.run_blocks(_selection(_ID)), _ID)

    def test_id_without_conversation_is_named(self) -> None:
        self.conversation(_CLAUDE)
        selected = self.run_blocks(_selection(_BOTH))
        self.assert_unnamed(selected)
        self.assertEqual(selected.stdout, "", _NO_LIST)

    @unittest.skipIf(os.geteuid() == 0, "root reads a directory its mode closes")
    def test_failed_lookup_is_not_masked(self) -> None:
        self.conversation(_CLAUDE)
        closed = self.home / ".codex" / "sessions" / "2026"
        closed.mkdir(parents=True)
        closed.chmod(0)
        self.addCleanup(closed.chmod, _OPEN)
        selected = self.run_blocks(_selection(_ID))
        self.assertNotEqual(selected.returncode, 0)
        self.assertEqual(selected.stdout, "", _NO_LIST)
        self.assertIn(f"{closed.relative_to(self.home)}': Permission denied", selected.stderr)


class TransferTest(_MoveCase):
    def test_selection_moves_into_the_volume(self) -> None:
        self.conversation(_CLAUDE)
        self.conversation(_SUBAGENT)
        moved = self.copying_in()
        self.assertEqual(moved.returncode, 0, moved.stderr)
        for relative in (_CLAUDE, _SUBAGENT):
            self.assertTrue((self.volume / relative).is_file(), relative)

    def test_failed_selection_fills_no_volume(self) -> None:
        self.conversation(_CLAUDE)
        moved = self.run_blocks(_selection(_BOTH), _block(_RECEIVE), _block(_INTO_VOLUME))
        self.assert_unnamed(moved)
        self.assertIn("no selection to copy", moved.stderr)
        self.assertEqual(list(self.volume.iterdir()), [], _NOTHING_COPIED)

    def test_selection_moves_back_out_of_the_volume(self) -> None:
        self.conversation(_CLAUDE, self.volume)
        self.conversation(_SUBAGENT, self.volume)
        moved = self.run_blocks(*self.moving_back(_ID))
        self.assertEqual(moved.returncode, 0, moved.stderr)
        self.assertEqual(moved.stdout, f"{_CLAUDE}\n{_BESIDE}\n")
        for relative in (_CLAUDE, _SUBAGENT):
            self.assertTrue((self.home / relative).is_file(), relative)

    def test_failed_selection_fills_no_home(self) -> None:
        self.conversation(_CLAUDE, self.volume)
        moved = self.run_blocks(*self.moving_back(_BOTH))
        self.assert_unnamed(moved)
        self.assertEqual(list(self.home.iterdir()), [], _NOTHING_COPIED)

    def test_links_into_the_volume_keep_newer_ones(self) -> None:
        self.link_between(self.home, self.volume)
        compared = self.copying_in(self.compare)
        self.assertIn(_KEPT_SAID, compared.stderr, _COPY_RAN)
        for relative, newer in _NEWER_BEHIND_LINKS:
            held = (self.volume / relative).read_text(encoding=support.ENCODING)
            self.assertEqual(held, newer, _NEWER_STAY)
        self.assertNotIn(_SAME, compared.stdout)

    def test_links_out_of_the_volume_keep_newer_ones(self) -> None:
        self.link_between(self.volume, self.home)
        compared = self.run_blocks(*self.moving_back(_ID), self.compare)
        self.assertIn(_KEPT_SAID, compared.stderr, _COPY_RAN)
        for relative, newer in _NEWER_BEHIND_LINKS:
            held = (self.home / relative).read_text(encoding=support.ENCODING)
            self.assertEqual(held, newer, _NEWER_STAY)
        self.assertNotIn(_SAME, compared.stdout)

    def link_between(self, source: Path, destination: Path) -> None:
        """Give `source` a transcript linked, after it was last written, to an older file beside it, and
        `destination` an older link to a newer transcript, beside a link to a directory holding a newer file."""
        for home, relative, held, when in (
            (source, _LINKED_TO, _FIRST_LINE, _EARLIER),
            (destination, _SAVED, _NEWER, _LATER),
            (destination, _KEPT_FILE, _NEWER_BESIDE, _LATER),
        ):
            self.conversation(relative, home)
            (home / relative).write_text(held, encoding=support.ENCODING)
            os.utime(home / relative, (when, when))
        (source / _CLAUDE).symlink_to(_LINKED_TO.removeprefix(f"{_PROJECT}/"))
        (destination / _BESIDE).symlink_to("kept", target_is_directory=True)
        transcript = destination / _CLAUDE
        transcript.symlink_to(f"../../../{_SAVED}")
        os.utime(transcript, (_LONG_AGO, _LONG_AGO), follow_symlinks=False)


class BothWaysTest(_MoveCase):
    def both_ways(self, ids: str, before_copy: str = "") -> tuple[_Copy, _Copy]:
        """Each copy of the conversations `ids` names, its source, destination, and blocks, with `before_copy` run
        just before the copy itself, in both directions."""
        into = (_selection(ids), _block(_RECEIVE), before_copy, _block(_INTO_VOLUME))
        *selected, copied = self.moving_back(ids)
        back = (*selected, before_copy, copied)
        return (self.home, self.volume, into), (self.volume, self.home, back)

    @unittest.skipIf(os.geteuid() == 0, _ROOT_READS)
    def test_unreadable_conversation_fills_nothing(self) -> None:
        for source, destination, blocks in self.both_ways(_BOTH):
            with self.subTest(source=source.name):
                shutil.rmtree(destination / ".claude", ignore_errors=True)
                self.conversation(_CLAUDE, source)
                self.conversation(_SECOND_CLAUDE, source)
                (source / _SECOND_CLAUDE).chmod(0)
                moved = self.run_blocks(*blocks)
                self.assertNotEqual(moved.returncode, 0)
                self.assertIn(_DENIED, moved.stderr)
                self.assertEqual(list(destination.iterdir()), [], _NOTHING_COPIED)

    def test_misfiled_rollout_fills_nothing(self) -> None:
        for source, destination, blocks in self.both_ways(_ID):
            with self.subTest(source=source.name):
                shutil.rmtree(destination / ".codex", ignore_errors=True)
                self.conversation(_CODEX, source)
                (source / _CODEX).write_text(f"{_MISFILED}\n", encoding=support.ENCODING)
                moved = self.run_blocks(*blocks, self.compare)
                self.assertNotEqual(moved.returncode, 0)
                self.assertIn(_MISFILED_SAID, moved.stderr)
                self.assertNotIn(_SAME, moved.stdout)
                self.assertEqual(list(destination.iterdir()), [], _NOTHING_COPIED)

    def test_newer_copy_stays_and_differs(self) -> None:
        for source, destination, blocks in self.both_ways(_ID):
            with self.subTest(source=source.name):
                self.conversation(_CLAUDE, source)
                os.utime(source / _CLAUDE, (_EARLIER, _EARLIER))
                newer = destination / _CLAUDE
                newer.parent.mkdir(parents=True, exist_ok=True)
                newer.write_text(_NEWER, encoding=support.ENCODING)
                compared = self.run_blocks(*blocks, self.compare)
                self.assertIn(_KEPT_SAID, compared.stderr, "the copy ran and kept the newer file")
                self.assertEqual(newer.read_text(encoding=support.ENCODING), _NEWER, "the newer copy stays")
                self.assertNotEqual(compared.returncode, 0)
                self.assertNotIn(_SAME, compared.stdout)

    @unittest.skipIf(os.geteuid() == 0, "root lists a directory its mode closes")
    def test_unlistable_conversations_fill_nothing(self) -> None:
        for source, destination, blocks in self.both_ways(_ID):
            with self.subTest(source=source.name):
                held = self.older_database_beside_a_log(source, destination)
                held.parent.chmod(_UNLISTABLE)
                moved = self.run_blocks(*blocks)
                held.parent.chmod(_OPEN)
                self.assertNotEqual(moved.returncode, 0)
                self.assertIn(_DENIED, moved.stderr)
                self.assertEqual(held.read_text(encoding=support.ENCODING), _PREVIOUS, _DATABASE_STAYS)
                self.assertEqual(list(destination.glob(_REPLACED)), [], _NOTHING_ASIDE)

    def test_failed_database_lookup_fills_nothing(self) -> None:
        for source, destination, blocks in self.both_ways(_ID, _FAILING_GREP):
            with self.subTest(source=source.name):
                held = self.older_database_beside_a_log(source, destination)
                moved = self.run_blocks(*blocks)
                self.assertNotEqual(moved.returncode, 0)
                self.assertIn("could not be listed; nothing copied", moved.stderr)
                self.assertEqual(held.read_text(encoding=support.ENCODING), _PREVIOUS, _DATABASE_STAYS)
                self.assertEqual(list(destination.glob(_REPLACED)), [], _NOTHING_ASIDE)

    def older_database_beside_a_log(self, source: Path, destination: Path) -> Path:
        """Give `source` a conversation's database and `destination` an older copy of it beside a log; that copy."""
        shutil.rmtree(destination / ".gemini", ignore_errors=True)
        self.conversation(_DATABASE, source)
        self.conversation(_WAL, destination)
        held = destination / _DATABASE
        held.write_text(_PREVIOUS, encoding=support.ENCODING)
        os.utime(held, (_EARLIER, _EARLIER))
        return held


class ConversationSetTest(_MoveCase):
    def test_round_trip_keeps_the_latest_turns(self) -> None:
        self.leave_unsettled_logs()
        self.assert_compared(self.copying_in(self.compare))
        self.assertEqual(self.turns(self.volume, "2"), _BOTH_TURNS)
        self.assertFalse((self.volume / _WAL).exists(), "closing the volume's last connection checkpointed its log")
        back = self.run_blocks(*self.moving_back(_ID), self.compare)
        self.assert_compared(back)
        self.assertEqual(self.turns(self.home), _BOTH_TURNS)
        self.assert_kept_aside(self.volume, _WAL)
        self.assert_kept_aside(self.home, _DATABASE, _WAL)
        displaced = next(self.home.glob(_REPLACED))
        self.assertEqual(self.turns(displaced), "1\n", "the displaced database keeps the turn its log alone held")

    def test_comparison_shows_a_lone_sidecar(self) -> None:
        for home in (self.home, self.volume):
            self.conversation(_DATABASE, home)
        self.conversation(_WAL)
        compared = self.run_blocks(_selection(_ID, listed=False), self.compare)
        self.assertNotEqual(compared.returncode, 0)
        self.assertNotIn(_SAME, compared.stdout)
        self.assertIn(_WAL, compared.stderr)

    @unittest.skipIf(os.geteuid() == 0, _ROOT_READS)
    def test_alike_failures_fail_the_comparison(self) -> None:
        for held in (self.home, self.volume):
            self.conversation(_SECOND_CLAUDE, held)
        lacking = self.run_blocks(_selection(_BOTH, listed=False), self.compare)
        # The first id's transcript, unreadable on both sides, is hashed before the second's, which reads.
        for unread in (self.home, self.volume):
            self.conversation(_CLAUDE, unread)
            (unread / _CLAUDE).chmod(0)
        unreadable = self.run_blocks(_selection(_BOTH, listed=False), self.compare)
        for compared in (lacking, unreadable):
            self.assertNotEqual(compared.returncode, 0, compared.stdout)
            self.assertNotIn(_SAME, compared.stdout)
        self.assertIn(f"no conversation is named {_ID}", lacking.stderr)
        self.assertIn(_DENIED, unreadable.stderr)

    def test_moved_cli_home_fails_the_comparison(self) -> None:
        settings = self.volume / _SETTINGS_FILE
        settings.parent.mkdir(parents=True)
        settings.write_text(f"CLAUDE_CONFIG_DIR={_MOVED_HOME}\n", encoding=support.ENCODING)
        self.conversation(_CLAUDE)
        compared = self.copying_in(self.compare)
        self.assertNotEqual(compared.returncode, 0, "the copy lands in the default home, which the volume's CLI leaves")
        self.assertNotIn(_SAME, compared.stdout)
        self.assertIn("the settings here set CODEX_HOME or CLAUDE_CONFIG_DIR", compared.stderr)

    def leave_unsettled_logs(self) -> None:
        """Give the host a database whose first turn is in its log alone, and the volume a later, stale log of it."""
        host = self.home / _DATABASE
        host.parent.mkdir(parents=True)
        writer = (sys.executable, "-c", _UNCHECKPOINTED, host)
        subprocess.run(writer, check=True, timeout=support.TIMEOUT)
        # Written after the host's files, so tar's --keep-newer-files alone would keep it over the host's log.
        self.conversation(_WAL, self.volume)
        # Each home's log a link to the file holding it, which, moved aside first, would leave the log leading nowhere.
        for home in (self.home, self.volume):
            log = home / _WAL
            log.rename(log.with_name(_HELD_LOG))
            log.symlink_to(_HELD_LOG)

    def turns(self, home: Path, *added: str) -> str:
        """Every turn the database in `home` holds, once `added` are written to it and its connection closed."""
        held = subprocess.run(
            (sys.executable, "-c", _TURNS, home / _DATABASE, *added),
            capture_output=True, text=True, check=True, timeout=support.TIMEOUT,
        )
        return held.stdout

    def assert_kept_aside(self, home: Path, *displaced: str) -> None:
        """That `home` moved the files `displaced` names aside, into its directory of replaced conversations."""
        replaced = next(home.glob(_REPLACED))
        for relative in displaced:
            kept = replaced / relative
            self.assertTrue(kept.is_file(), f"{home.name} keeps {relative} aside")
