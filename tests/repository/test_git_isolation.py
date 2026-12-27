# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Git run through the shared runner reads past the operator's per-user git files and inherited git variables."""
from __future__ import annotations

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests.repository import image_test_support, test_fuzz_build
from tests.support.git import run_git
from tests.support.git_sandbox import BASE_BRANCH, SEED_FILES, seeded_remote
from tests.support.line_scanning import _tracked_text_files

_XDG_CONFIG_HOME = "XDG_CONFIG_HOME"

# A per-user ignore file naming every file the seed commits.
_IGNORES_THE_SEED = "".join(f"{name}\n" for name in SEED_FILES)

# Where git looks for that file even with global config detached: under
# `$HOME/.config`, or under `XDG_CONFIG_HOME` when that is set.
_CONFIG_HOMES = ((".config", False), ("xdg", True))

# A file this checkout tracks, which every listing of its tracked files names.
_TRACKED = "README.md"

# Each reading of the files this checkout tracks, as the paths it lists.
_LISTINGS = (
    ("the line scan", lambda: [relative for relative, _path in _tracked_text_files()]),
    ("the image context", image_test_support.tracked),
    ("the fuzzing context", test_fuzz_build._tracked),
)


def _seeded_paths(home: Path, config_home: Path, *, named: bool) -> list[str]:
    """Seed a remote under `home`, the ignore file planted in `config_home`; the paths its base commits.

    `named` sets `XDG_CONFIG_HOME` to `config_home`; otherwise it is unset.
    """
    (config_home / "git").mkdir(parents=True)
    (config_home / "git" / "ignore").write_text(_IGNORES_THE_SEED)
    settings = {"HOME": str(home), _XDG_CONFIG_HOME: str(config_home)}
    with patch.dict(os.environ, settings):
        if not named:
            os.environ.pop(_XDG_CONFIG_HOME)
        remote, _clone = seeded_remote(home)
        return run_git("ls-tree", "-r", "--name-only", BASE_BRANCH, cwd=remote).split()


class SeededRemoteIsolationTest(unittest.TestCase):
    """A per-user ignore file naming the seed leaves the seed committed."""

    def test_a_user_ignore_file_leaves_the_seed(self) -> None:
        for directory, named in _CONFIG_HOMES:
            with self.subTest(config_home=directory):
                home = Path(self.enterContext(TemporaryDirectory()))
                tracked = _seeded_paths(home, home / directory, named=named)

                self.assertEqual(tracked, list(SEED_FILES))


class TrackedListingIsolationTest(unittest.TestCase):
    """An index the operator's environment names hides no tracked file from a listing."""

    def test_an_inherited_index_hides_no_tracked_file(self) -> None:
        # An empty alternate index, as a hook or a script exporting
        # `GIT_INDEX_FILE` leaves behind: reading it would list nothing.
        other_index = Path(self.enterContext(TemporaryDirectory())) / "other-index"
        inherited = {"GIT_INDEX_FILE": str(other_index)}
        for name, listing in _LISTINGS:
            with self.subTest(listing=name), patch.dict(os.environ, inherited):
                self.assertIn(_TRACKED, listing())


if __name__ == "__main__":
    unittest.main()
