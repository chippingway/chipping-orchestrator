# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pytest processes of a parallel run: how each is launched, and how each ended."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from tests.support.parallel import outcomes as _outcomes, shares as _shares

_ENCODING = "utf-8"
# The statuses pytest ends with where no test failed: every one passed, or none
# was collected.
_PASSED = 0
_COLLECTED_NOTHING = 5


@dataclass(frozen=True)
class Finished:
    """One process that ended: the status it ended with, its log, and every outcome it reported."""

    number: int
    returncode: int
    seconds: float
    log: Path
    outcomes: tuple[_outcomes.Outcome, ...]

    @property
    def collected_nothing(self) -> bool:
        return self.returncode == _COLLECTED_NOTHING and not self.tests(_outcomes.COLLECTED)

    @property
    def failed(self) -> bool:
        """Whether the process failed the run.

        Its status is not enough to say it did not, since the code it runs can
        end it with any: pytest's loop over the tests also has to have
        returned, and no test to have failed. That the loop started each test
        collected is not checked.

        Collecting no test is not a failure of one process: a share whose every
        module skips itself collects none, and one pytest over the whole suite
        would not fail over it. The run decides what none at all means.
        """
        broken = self.tests(_outcomes.FAILED, _outcomes.ERROR)
        if broken or not self.tests(_outcomes.COMPLETED):
            return True
        return self.returncode != _PASSED and not self.collected_nothing

    @property
    def unexplained(self) -> str:
        """How a failed process ended where no failed test accounts for it; "" where one does."""
        if self.returncode < 0:
            return self._killed()
        if self.failed and not self.tests(_outcomes.FAILED, _outcomes.ERROR):
            return f"exited with status {self.returncode}, naming no failed test"
        return ""

    def tests(self, *categories: str) -> dict[str, str]:
        """What was said of each test reported in `categories`, in order, each test once."""
        reported: dict[str, str] = {}
        for outcome in self.outcomes:
            if outcome.category in categories:
                reported.setdefault(outcome.test, outcome.said)
        return reported

    def _killed(self) -> str:
        """The signal that ended the process, the last test it started, and how many it never started.

        The process may have ended in that test or at any point after it.
        """
        name = _signal_name(-self.returncode)
        started = self.tests(_outcomes.STARTED)
        last = next(reversed(started), "none")
        unstarted = len(self.tests(_outcomes.COLLECTED)) - len(started)
        return f"killed by {name}, last test started: {last}, {unstarted} collected tests never started"


def _signal_name(number: int) -> str:
    """What Python calls a signal, or its number where Python has no name for it, as for most real-time ones."""
    try:
        return signal.Signals(number).name
    except ValueError:
        return f"signal {number}"


@dataclass(frozen=True)
class Launcher:
    """Starts a pytest process per share, each writing its log and its outcomes into `directory`.

    `options` are the pytest options every process takes, and `environment`
    what each finds in its environment beside the runner's own, given its
    number.
    """

    directory: Path
    options: Sequence[str]
    environment: Callable[[int], Mapping[str, str]]
    _alive: set[subprocess.Popen[bytes]] = field(default_factory=set)

    def run(self, shares: Sequence[_shares.Share], at_once: int) -> Iterator[Finished]:
        """Each share's process as it ends, `at_once` of them running at a time.

        Every process still running is stopped when the caller stops reading,
        so an interrupted run leaves none behind.
        """
        with ThreadPoolExecutor(at_once) as pool, self._stopping(pool):
            launched = [
                pool.submit(self._run, number, share)
                for number, share in enumerate(shares, start=1)
            ]
            for ended in as_completed(launched):
                yield ended.result()

    @contextmanager
    def _stopping(self, pool: ThreadPoolExecutor) -> Iterator[None]:
        try:
            yield
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
            for process in tuple(self._alive):
                process.terminate()

    def _run(self, number: int, share: _shares.Share) -> Finished:
        named = self._named(number)
        # A file pytest reads its arguments from, which stays beside the log:
        # `pytest @<file>` runs again what this process ran.
        listed = named.with_suffix(".share")
        listed.write_text("\n".join(map(str, share)), encoding=_ENCODING)
        reported = named.with_suffix(".outcomes")
        started = time.monotonic()
        status = self._ended(number, (
            *self.options, *_outcomes.recording_options(reported), f"@{listed}",
        ))
        return Finished(
            number, status, time.monotonic() - started,
            named.with_suffix(".log"), tuple(_outcomes.read(reported)),
        )

    def _named(self, number: int) -> Path:
        """What each file of process `number` is called, without its suffix."""
        return self.directory / f"process-{number}"

    def _ended(self, number: int, options: Sequence[str]) -> int:
        """The status process `number`, given `options`, ends with, its output written to its log."""
        with self._named(number).with_suffix(".log").open("wb") as log:
            process = subprocess.Popen(
                (sys.executable, "-m", "pytest", *options),
                cwd=_shares.REPO_ROOT,
                env={**os.environ, **self.environment(number)},
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        self._alive.add(process)
        status = process.wait()
        self._alive.discard(process)
        return status
