# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The operations runbook's conversation moves, run as written on disposable homes and a stand-in for Docker.

The selection looks only in the CLI homes there are, so a home with Claude
Code's conversations alone lists them, and finds a Claude Code conversation by
its transcript and an Antigravity one by its database, the files beside them
moving with them but never standing in for them. Each of those, and a Codex
rollout, counts only as a file or a link leading to one, never as a directory
or a link leading nowhere. The selection fails, removing the list, where no
home holds a conversation by an id, naming the id, and where a lookup fails,
though a later home's lookup succeeds, saying what `find` said. Each copy, into
the home volume and back out of it, moves the selected files, refuses after a
failed selection, copying nothing, and fails, unpacking nothing, where a
selected file cannot be read. An Antigravity conversation crosses as one set: a
round trip through the volume first moves aside the files each home held of it,
so neither copy's database lands beside a stale write-ahead log, and the
comparison passes after each copy and shows a file beside a database that only
one home holds. It fails where both homes lack a conversation, or cannot read
one, alike, and where a file the selection carries is a link the copy carries
without its target.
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
# What a conversation file starts with: the id a Codex rollout's first line carries.
_FIRST_LINE = json.dumps({"payload": {"id": _ID}})
_OPEN = 0o700
_NO_LIST = "no list is shown"
_NOTHING_COPIED = "nothing is copied"
_ROOT_READS = "root reads a file its mode closes"
_DENIED = "Permission denied"
_REPLACED = ".replaced-conversations.*"
_BOTH_TURNS = "1 2\n"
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


def _selection(ids: str) -> str:
    """The runbook's selection in the host's home over `ids`, through the look at its list."""
    return _block(_IDS_LINE).replace(_IDS_LINE, f"ids='{ids}'")


def _settings(ids: str) -> str:
    """The runbook's settings of `ids` and `selection` alone, which every later block reads."""
    return _selection(ids).partition(_LIST_MADE)[0]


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

    def select_first(self, *later: str) -> subprocess.CompletedProcess[str]:
        """Run the selection over the first id in the host's home, then `later`."""
        return self.run_blocks(_selection(_ID), *later)

    def copying_in(self, *later: str) -> subprocess.CompletedProcess[str]:
        """Select the first id's conversations in the host's home, copy them into the volume, then run `later`."""
        return self.select_first(_block(_RECEIVE), _block(_INTO_VOLUME), *later)

    def moving_back(self, ids: str) -> tuple[str, ...]:
        """The blocks moving the conversations `ids` name back to the host: `ids` and `selection` set, then those."""
        return (_settings(ids), _block(_RECEIVE), _block(_SELECTED_IN_VOLUME), _block(_OUT_OF_VOLUME))

    def assert_unnamed(self, ran: subprocess.CompletedProcess[str], unnamed: str = _UNNAMED) -> None:
        """That `ran` failed on the id `unnamed`, which no conversation is named by, leaving no list."""
        self.assertNotEqual(ran.returncode, 0)
        self.assertIn(f"no conversation is named {unnamed}\n", ran.stderr)
        self.assertEqual(list(self.temporary.iterdir()), [], "no list is left")


class SelectionTest(_MoveCase):
    def test_claude_code_home_alone_is_listed(self) -> None:
        self.conversation(_CLAUDE)
        selected = self.select_first()
        self.assertEqual(selected.returncode, 0, selected.stderr)
        self.assertEqual(selected.stdout, f"{_CLAUDE}\n")

    def test_transcript_brings_its_directory(self) -> None:
        self.conversation(_CLAUDE)
        self.conversation(_SUBAGENT)
        selected = self.select_first()
        self.assertEqual(selected.returncode, 0, selected.stderr)
        self.assertEqual(selected.stdout, f"{_CLAUDE}\n{_BESIDE}\n")

    def test_what_only_looks_like_one_is_unnamed(self) -> None:
        for directory in (_SUBAGENT, f"{_CLAUDE}/stray", f"{_DATABASE}/stray"):
            self.conversation(directory)
        rollout = self.home / _CODEX
        rollout.parent.mkdir(parents=True)
        rollout.symlink_to("missing.jsonl")
        selected = self.select_first()
        self.assertNotEqual(selected.returncode, 0)
        self.assertEqual(selected.stdout, "", _NO_LIST)
        self.assertEqual(selected.stderr, f"no conversation is named {_ID}\n")

    def test_database_brings_its_sidecars(self) -> None:
        self.conversation(_DATABASE)
        self.conversation(_WAL)
        selected = self.select_first()
        self.assertEqual(selected.returncode, 0, selected.stderr)
        self.assertCountEqual(selected.stdout.splitlines(), [_DATABASE, _WAL])

    @unittest.skipUnless(shutil.which("jq"), "the runbook reads each Codex file's id with jq")
    def test_every_home_there_is_is_listed(self) -> None:
        self.conversation(_CLAUDE)
        self.conversation(_CODEX)
        selected = self.select_first()
        self.assertEqual(selected.returncode, 0, selected.stderr)
        self.assertEqual(selected.stdout.splitlines(), [_CODEX, _CLAUDE, _ID])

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
        selected = self.select_first()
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

    @unittest.skipIf(os.geteuid() == 0, _ROOT_READS)
    def test_unreadable_conversation_fills_nothing(self) -> None:
        into = (_selection(_BOTH), _block(_RECEIVE), _block(_INTO_VOLUME))
        for source, destination, blocks in (
            (self.home, self.volume, into),
            (self.volume, self.home, self.moving_back(_BOTH)),
        ):
            with self.subTest(source=source.name):
                shutil.rmtree(destination / ".claude", ignore_errors=True)
                self.conversation(_CLAUDE, source)
                self.conversation(_SECOND_CLAUDE, source)
                (source / _SECOND_CLAUDE).chmod(0)
                moved = self.run_blocks(*blocks)
                self.assertNotEqual(moved.returncode, 0)
                self.assertIn(_DENIED, moved.stderr)
                self.assertEqual(list(destination.iterdir()), [], _NOTHING_COPIED)

    def test_lone_sidecar_fills_nothing(self) -> None:
        into = (_selection(_ID), _block(_RECEIVE), _block(_INTO_VOLUME))
        for source, destination, blocks in (
            (self.home, self.volume, into),
            (self.volume, self.home, self.moving_back(_ID)),
        ):
            with self.subTest(source=source.name):
                shutil.rmtree(destination / ".gemini", ignore_errors=True)
                self.conversation(_WAL, source)
                moved = self.run_blocks(*blocks)
                self.assert_unnamed(moved, _ID)
                self.assertEqual(list(destination.iterdir()), [], _NOTHING_COPIED)

    def test_link_out_of_the_copy_fails_comparison(self) -> None:
        self.conversation(_LINKED_TO)
        self.conversation(_SAVED)
        (self.home / _CLAUDE).symlink_to(_LINKED_TO.removeprefix(f"{_PROJECT}/"))
        (self.home / _SUBAGENT).parent.mkdir(parents=True)
        (self.home / _SUBAGENT).symlink_to(f"../../../../../{_SAVED}")
        compared = self.copying_in(_block(_COMPARE))
        self.assertNotEqual(compared.returncode, 0, "the copy carries the link alone, leading nowhere in the volume")
        self.assertIn(_CLAUDE, compared.stdout, "a transcript linked to a file is selected")
        self.assertIn(f"sha256sum: {_SUBAGENT}: No such file or directory", compared.stderr)


class ConversationSetTest(_MoveCase):
    def test_round_trip_keeps_the_latest_turns(self) -> None:
        self.leave_unsettled_logs()
        self.assert_compared(self.copying_in(_block(_COMPARE)))
        self.assertEqual(self.turns(self.volume, "2"), _BOTH_TURNS)
        self.assertFalse((self.volume / _WAL).exists(), "closing the volume's last connection checkpointed its log")
        back = self.run_blocks(*self.moving_back(_ID), _block(_COMPARE))
        self.assert_compared(back)
        self.assertEqual(self.turns(self.home), _BOTH_TURNS)
        self.assert_kept_aside(self.volume, _WAL)
        self.assert_kept_aside(self.home, _DATABASE, _WAL)

    def test_comparison_shows_a_lone_sidecar(self) -> None:
        for home in (self.home, self.volume):
            self.conversation(_DATABASE, home)
        self.conversation(_WAL)
        compared = self.run_blocks(_settings(_ID), _block(_COMPARE))
        self.assertNotEqual(compared.returncode, 0)
        self.assertNotIn(_SAME, compared.stdout)
        self.assertIn(_WAL, compared.stderr)

    @unittest.skipIf(os.geteuid() == 0, _ROOT_READS)
    def test_alike_failures_fail_the_comparison(self) -> None:
        for held in (self.home, self.volume):
            self.conversation(_SECOND_CLAUDE, held)
        lacking = self.run_blocks(_settings(_BOTH), _block(_COMPARE))
        # The first id's transcript, unreadable on both sides, is hashed before the second's, which reads.
        for unread in (self.home, self.volume):
            self.conversation(_CLAUDE, unread)
            (unread / _CLAUDE).chmod(0)
        unreadable = self.run_blocks(_settings(_BOTH), _block(_COMPARE))
        for compared in (lacking, unreadable):
            self.assertNotEqual(compared.returncode, 0, compared.stdout)
            self.assertNotIn(_SAME, compared.stdout)
        self.assertIn(f"no conversation is named {_ID}", lacking.stderr)
        self.assertIn(_DENIED, unreadable.stderr)

    def leave_unsettled_logs(self) -> None:
        """Give the host a database whose first turn is in its log alone, and the volume a later, stale log of it."""
        host = self.home / _DATABASE
        host.parent.mkdir(parents=True)
        writer = (sys.executable, "-c", _UNCHECKPOINTED, host)
        subprocess.run(writer, check=True, timeout=support.TIMEOUT)
        # Written after the host's files, so tar's --keep-newer-files alone would keep it over the host's log.
        self.conversation(_WAL, self.volume)

    def turns(self, home: Path, *added: str) -> str:
        """Every turn the database in `home` holds, once `added` are written to it and its connection closed."""
        held = subprocess.run(
            (sys.executable, "-c", _TURNS, home / _DATABASE, *added),
            capture_output=True, text=True, check=True, timeout=support.TIMEOUT,
        )
        return held.stdout

    def assert_compared(self, ran: subprocess.CompletedProcess[str]) -> None:
        """That `ran` copied and then found both homes holding the same conversations."""
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertTrue(ran.stdout.endswith(f"{_SAME}\n"), ran.stdout)

    def assert_kept_aside(self, home: Path, *displaced: str) -> None:
        """That `home` moved the files `displaced` names aside, into its directory of replaced conversations."""
        replaced = next(home.glob(_REPLACED))
        for relative in displaced:
            kept = replaced / relative
            self.assertTrue(kept.is_file(), f"{home.name} keeps {relative} aside")
