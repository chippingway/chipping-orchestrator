# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The operations runbook's conversation moves, run as written on disposable homes and a stand-in for Docker.

The selection looks only in the CLI homes there are, so a home with Claude
Code's conversations alone lists them, and finds a Claude Code conversation by
its transcript and an Antigravity one by its database, the files beside them
moving with them but never standing in for them. It fails, removing the list,
where no home holds a conversation by an id, naming the id, and where a lookup
fails, though a later home's lookup succeeds, saying what `find` said. Each
copy, into the home volume and back out of it, moves the selected files, and
refuses after a failed selection, copying nothing.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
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
_ID = "019a2b3c-first-id"
_UNNAMED = "7d4e5f60-second-id"
_BOTH = f"{_ID} {_UNNAMED}"
_PROJECT = ".claude/projects/-srv-projects-api"
_CLAUDE = f"{_PROJECT}/{_ID}.jsonl"
_BESIDE = f"{_PROJECT}/{_ID}"
_SUBAGENT = f"{_BESIDE}/subagents/agent-a1.jsonl"
_CODEX = f".codex/sessions/2026/01/02/rollout-2026-01-02T03-04-05-{_ID}.jsonl"
_DATABASE = f".gemini/antigravity-cli/conversations/{_ID}.db"
_WAL = f"{_DATABASE}-wal"
# What a conversation file starts with: the id a Codex rollout's first line carries.
_FIRST_LINE = json.dumps({"payload": {"id": _ID}})
_OPEN = 0o700
_NO_LIST = "no list is shown"
_NOTHING_COPIED = "nothing is copied"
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

    def test_lone_transcript_directory_is_unnamed(self) -> None:
        self.conversation(_SUBAGENT)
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
        moved = self.select_first(_block(_INTO_VOLUME))
        self.assertEqual(moved.returncode, 0, moved.stderr)
        for relative in (_CLAUDE, _SUBAGENT):
            self.assertTrue((self.volume / relative).is_file(), relative)

    def test_failed_selection_fills_no_volume(self) -> None:
        self.conversation(_CLAUDE)
        moved = self.run_blocks(_selection(_BOTH), _block(_INTO_VOLUME))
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

    def test_lone_sidecar_fills_no_volume(self) -> None:
        self.conversation(_WAL)
        moved = self.select_first(_block(_INTO_VOLUME))
        self.assert_unnamed(moved, _ID)
        self.assertEqual(list(self.volume.iterdir()), [], _NOTHING_COPIED)

    def test_lone_sidecar_fills_no_home(self) -> None:
        self.conversation(_WAL, self.volume)
        moved = self.run_blocks(*self.moving_back(_ID))
        self.assert_unnamed(moved, _ID)
        self.assertEqual(list(self.home.iterdir()), [], _NOTHING_COPIED)

    def moving_back(self, ids: str) -> tuple[str, ...]:
        """The blocks moving the conversations `ids` name back to the host: `ids` and `selection` set, then those."""
        settings = _selection(ids).partition(_LIST_MADE)[0]
        return (settings, _block(_SELECTED_IN_VOLUME), _block(_OUT_OF_VOLUME))
