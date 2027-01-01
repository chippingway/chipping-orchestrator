# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Run the suite, or the test paths given, over several pytest processes at once.

    python -m tests.support.parallel [PATH ...] [--ignore PATH] [--processes N] [--cov SOURCE]

The command fails when any process fails, errors, or is killed, when nothing
was collected at all, and when combining or reporting the coverage data raises
an error. Each process's log stays in the directory the first line names; what
the processes share to do the run's work once -- the import-probe recordings and
the coverage data -- is removed with the run.
"""
from __future__ import annotations

import signal
import sys
import tempfile
import time
from collections.abc import Sequence
from operator import attrgetter
from pathlib import Path

import pytest

from tests.support.parallel import arguments, coverage_data, shares, summary
from tests.support.parallel.processes import Finished, Launcher
from tests.support.probe_recordings import RECORDINGS_DIRECTORY

# What a shell adds to the number of the signal that ended a command.
_SIGNALLED = 128


def main() -> int:
    asked = arguments.read(None)
    signal.signal(signal.SIGTERM, _stop)
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="parallel-tests-shared-") as shared:
        ended = _run(asked, Path(shared))
        _say(*(summary.failed_log(process) for process in ended if process.failed))
        unreported = coverage_data.report(Path(shared)) if asked.cov else ""
    if asked.collect_only:
        _say(*summary.collected(ended))
    _say(summary.short_summary(ended, time.monotonic() - started, unreported))
    return _status(ended, unreported)


def _run(asked: arguments.Asked, shared: Path) -> list[Finished]:
    """Every process of the run, in order, each announced as it ends."""
    split = shares.split(shares.test_files(asked.paths, asked.ignore), asked.processes)
    launcher = Launcher(
        Path(tempfile.mkdtemp(prefix="parallel-tests-")),
        _options(asked),
        lambda number: {
            RECORDINGS_DIRECTORY: str(shared),
            **(coverage_data.data_file(shared, number) if asked.cov else {}),
        },
    )
    _say(summary.opening(split, asked.processes, launcher.directory))
    ended = []
    for process in launcher.run(split, asked.processes):
        _say(summary.ending(process))
        ended.append(process)
    return sorted(ended, key=attrgetter("number"))


def _options(asked: arguments.Asked) -> tuple[str, ...]:
    """The pytest options every process takes."""
    return (
        # The processes would write their caches over each other's.
        "-p", "no:cacheprovider",
        *(coverage_data.measuring_options(asked.cov) if asked.cov else ()),
        *(("--collect-only", "-q") if asked.collect_only else ()),
    )


def _status(ended: Sequence[Finished], unreported: str) -> int:
    """What the command exits with, as one pytest over the same tests would.

    Except that `unreported`, an error in making the coverage report, fails it,
    where `pytest --cov` only warns of one coverage itself raises.
    """
    if unreported or any(process.failed for process in ended):
        return pytest.ExitCode.TESTS_FAILED
    nothing = all(process.collected_nothing for process in ended)
    return pytest.ExitCode.NO_TESTS_COLLECTED if nothing else pytest.ExitCode.OK


def _stop(number: int, _frame: object) -> None:
    """End on a signal as on Ctrl-C: the processes are stopped and what the run shared is removed."""
    sys.exit(_SIGNALLED + number)


def _say(*blocks: str) -> None:
    for block in blocks:
        sys.stdout.write(f"{block}\n")
    sys.stdout.flush()


if __name__ == "__main__":
    sys.exit(main())
