# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A checkout of its own for the parallel command, holding only the tests a case writes.

The command walks the `tests/` directory it sits in, so a suite that fails on
purpose needs the command copied beside it. Everything a run leaves, its logs
and what its processes share, lands in the checkout's own temporary directory.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from tests.repository.layout_test_support import TESTS_ROOT

COMMAND = ("-m", "tests.support.parallel")
ENCODING = "utf-8"

_COPIED = ("__init__.py", "support/__init__.py", "support/import_probes.py", "support/probe_recordings.py")
_PACKAGE = "support/parallel"
# Past what any run in here takes on a loaded host; only a hung one waits it out.
_TIMEOUT_SECONDS = 300
# How long a test may take to start on a loaded host.
_ARRIVAL_SECONDS = 60
_POLL_SECONDS = 0.05
# What an enclosing parallel run hands its own processes, which a run in here
# must not write to.
_ENCLOSING = ("COVERAGE_FILE", "PARALLEL_RUN_RECORDINGS")


def ended(process: subprocess.Popen[str]) -> tuple[int, list[str]]:
    """The status `process` exits with, and the lines it prints."""
    printed = process.communicate(timeout=_TIMEOUT_SECONDS)[0]
    return process.returncode, printed.splitlines()


class ScratchSuite:
    """The checkout at `root`, run as a developer runs the real one."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.temporary = root / "temporary"
        self.temporary.mkdir()
        tests = root / "tests"
        shutil.copytree(TESTS_ROOT / _PACKAGE, tests / _PACKAGE)
        for copied in _COPIED:
            shutil.copy(TESTS_ROOT / copied, tests / copied)

    def write(self, sources: dict[str, str]) -> None:
        """Write each file, by its path from the checkout's root."""
        for name, source in sources.items():
            (self.root / name).write_text(source, encoding=ENCODING)

    def start(self, *arguments: str) -> subprocess.Popen[str]:
        """An interpreter started in the checkout with `arguments`, its output piped."""
        environment = dict(os.environ, TMPDIR=str(self.temporary))
        for handed in _ENCLOSING:
            environment.pop(handed, None)
        return subprocess.Popen(
            [sys.executable, *arguments],
            cwd=self.root,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

    def run(self, *arguments: str) -> tuple[int, list[str]]:
        """The status one parallel run exits with, and the lines it prints."""
        return ended(self.start(*COMMAND, *arguments))

    def arrived(self, expected: int) -> int:
        """How many tests have left an `arrived-*` file, once `expected` have or the time for it is up."""
        deadline = time.monotonic() + _ARRIVAL_SECONDS
        count = 0
        while count < expected and time.monotonic() < deadline:
            time.sleep(_POLL_SECONDS)
            count = len(list(self.root.glob("arrived-*")))
        return count

    def logs(self) -> list[Path]:
        """The log of every process the runs so far started."""
        return sorted(self.temporary.glob("parallel-tests-*/process-*.log"))

    def shared(self) -> list[Path]:
        """Every directory a run made for its processes to share and has not removed."""
        return list(self.temporary.glob("parallel-tests-shared-*"))
