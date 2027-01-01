# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a parallel run prints, closing as one pytest run closes.

The failures come last, after the skips and the coverage report, and in the
lines pytest's own short summary gives them: what keeps only the end of a
command's output, as a failed verification's notice does, keeps what failed.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Sequence
from pathlib import Path

from tests.support.parallel import outcomes as _outcomes
from tests.support.parallel.processes import Finished
from tests.support.parallel.shares import REPO_ROOT, Share

_WIDTH = 80
_NOT_COUNTED = frozenset((_outcomes.COLLECTED, _outcomes.STARTED, _outcomes.COMPLETED))


def opening(split: Sequence[Share], at_once: int, logs: Path) -> str:
    """One line on the run ahead, naming the directory of its logs."""
    files = sum(map(len, split))
    return f"{files} test files over {len(split)} processes, {at_once} at a time, logs in {logs}"


def ending(process: Finished) -> str:
    """One line on how `process` ended."""
    ended = process.unexplained or _Reported([process]).counted()
    return f"process {process.number} ended after {process.seconds:.1f}s: {ended}"


def failed_log(process: Finished) -> str:
    """The whole log of a process that failed, under a heading naming it."""
    heading = f" {process.log} ".center(_WIDTH, "#")
    written = process.log.read_text(encoding="utf-8", errors="replace")
    return f"{heading}\n{written}"


def collected(processes: Sequence[Finished]) -> list[str]:
    """The ID of every test collected, as often as one was."""
    return sorted(
        test for process in processes for test in process.tests(_outcomes.COLLECTED)
    )


def short_summary(processes: Sequence[Finished], seconds: float, unreported: str) -> str:
    """Every skip with its reason, every failed or errored test, and the counts of the whole run.

    `unreported` is the error that kept the coverage report from being made, "" where none did.
    """
    reported = _Reported(processes)
    coverage = [f"ERROR coverage report: {unreported}"] if unreported else []
    closing = f" {reported.counted()} in {seconds:.2f}s "
    return "\n".join((
        " short test summary info ".center(_WIDTH, "="),
        *reported.lines(),
        *coverage,
        closing.center(_WIDTH, "="),
    ))


class _Reported:
    """What closes the run, over what `processes` reported."""

    def __init__(self, processes: Sequence[Finished]) -> None:
        self._processes = processes
        self._outcomes = [outcome for process in processes for outcome in process.outcomes]

    def counted(self) -> str:
        """How many outcomes of each kind there are, as pytest's closing line counts them."""
        categories = Counter(outcome.category for outcome in self._outcomes)
        kinds = [
            f"{count} {category}" for category, count in sorted(categories.items())
            if category not in _NOT_COUNTED
        ]
        return ", ".join(kinds) or "no tests ran"

    def lines(self) -> Iterator[str]:
        """Each skip, then each test that failed or errored, then each process no such test accounts for."""
        yield from self._skips()
        yield from self._tests(_outcomes.FAILED)
        yield from self._tests(_outcomes.ERROR)
        for process in self._processes:
            if process.unexplained:
                yield f"ERROR process {process.number} {process.unexplained}"

    def _skips(self) -> Iterator[str]:
        """One line for each place and reason a test was skipped, with how many tests it skipped."""
        skipped = Counter(
            outcome.said.removeprefix(f"{REPO_ROOT}/")
            for outcome in self._outcomes if outcome.category == _outcomes.SKIPPED
        )
        for said, count in sorted(skipped.items()):
            yield f"SKIPPED [{count}] {said}"

    def _tests(self, category: str) -> Iterator[str]:
        """One line for each test reported in `category`, with the error it raised where pytest gives one."""
        for process in self._processes:
            for test, said in process.tests(category).items():
                named = f"{category.upper()} {test}"
                yield f"{named} - {said}" if said else named
