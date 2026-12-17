# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The operations runbook's selection of the conversations to move with a repository, run on disposable homes.

The selection looks only in the CLI homes there are, so a home with Claude
Code's conversations alone lists them; it fails, naming the id, where no home
holds a conversation by one, and fails where a lookup fails, though a later
home's lookup succeeds, saying what `find` said. Either way it shows no list.
"""
from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.repository import agent_bootstrap_test_support as support

_IDS = "ids='019a2b3c-first-id"
_SELECTION = "\nselection="
_SHOWN = '&& cat "$list"'
_OPEN = 0o700
_ID = "019a2b3c-first-id"
_CLAUDE = f".claude/projects/-srv-projects-api/{_ID}.jsonl"
_CODEX = f".codex/sessions/2026/01/02/rollout-2026-01-02T03-04-05-{_ID}.jsonl"


def _selection(ids: str) -> str:
    """The runbook's selection over `ids`, from its list of ids through the command that shows the list."""
    text = support.RUNBOOK.read_text(encoding=support.ENCODING)
    after_ids = text.partition(_IDS)[2]
    after_selection = after_ids.partition(_SELECTION)[2]
    commands = after_selection.partition(_SHOWN)[0]
    return f"ids='{ids}'{_SELECTION}{commands}{_SHOWN}"


class ConversationSelectionTest(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(self.enterContext(TemporaryDirectory()))
        self.home = root / "home"
        self.home.mkdir()
        (root / "tmp").mkdir()
        self.settings = {
            "HOME": str(self.home),
            "TMPDIR": str(root / "tmp"),
            "PATH": os.environ["PATH"],
        }

    def conversation(self, relative: str) -> None:
        """Give the home a conversation at `relative`."""
        written = self.home / relative
        written.parent.mkdir(parents=True, exist_ok=True)
        written.write_text("{}\n", encoding=support.ENCODING)

    def select(self, ids: str) -> subprocess.CompletedProcess[str]:
        """Run the runbook's selection over `ids` in the home, as its operator would."""
        return subprocess.run(
            ("bash", "-c", _selection(ids)),
            capture_output=True, text=True, check=False, timeout=support.TIMEOUT, env=self.settings,
        )

    def test_claude_code_home_alone_is_listed(self) -> None:
        self.conversation(_CLAUDE)
        selected = self.select(_ID)
        self.assertEqual(selected.returncode, 0, selected.stderr)
        self.assertEqual(selected.stdout, f"{_CLAUDE}\n")

    def test_every_home_there_is_is_listed(self) -> None:
        self.conversation(_CLAUDE)
        self.conversation(_CODEX)
        selected = self.select(_ID)
        self.assertEqual(selected.returncode, 0, selected.stderr)
        self.assertEqual(selected.stdout.splitlines(), [_CODEX, _CLAUDE])

    def test_id_without_conversation_is_named(self) -> None:
        self.conversation(_CODEX)
        selected = self.select(f"{_ID} 7d4e5f60-second-id")
        self.assertNotEqual(selected.returncode, 0)
        self.assertEqual(selected.stdout, "", "no list is shown")
        self.assertEqual(selected.stderr, "no conversation is named 7d4e5f60-second-id\n")

    @unittest.skipIf(os.geteuid() == 0, "root reads a directory its mode closes")
    def test_failed_lookup_is_not_masked(self) -> None:
        self.conversation(_CLAUDE)
        closed = self.home / ".codex" / "sessions" / "2026"
        closed.mkdir(parents=True)
        closed.chmod(0)
        self.addCleanup(closed.chmod, _OPEN)
        selected = self.select(_ID)
        self.assertNotEqual(selected.returncode, 0)
        self.assertEqual(selected.stdout, "", "no list is shown")
        self.assertIn(f"{closed.relative_to(self.home)}': Permission denied", selected.stderr)
