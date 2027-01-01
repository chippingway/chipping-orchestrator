# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One coverage report over what every process of a parallel run measured.

Each process measures the same source into a data file of its own and reports
nothing. Combined, their data is what one process running every test measures:
a line is covered when any of them ran it, and a module none imported is
still counted, since each process names every file of the source.
"""
from __future__ import annotations

import sys
import traceback
from collections.abc import Mapping, Sequence
from pathlib import Path

from coverage import Coverage

_DATA_FILE = "COVERAGE_FILE"


def measuring_options(source: str) -> tuple[str, ...]:
    """The pytest options that measure `source` and leave reporting it to the run."""
    return f"--cov={source}", "--cov-report="


def data_file(directory: Path, number: int) -> Mapping[str, str]:
    """The environment that has process `number` write its data into `directory`."""
    return {_DATA_FILE: str(directory / f"coverage-{number}")}


def report(directory: Path) -> str:
    """Combine the data in `directory` where a plain `pytest --cov` leaves its own, and print the report.

    Returns the error raised in doing so, "" where none was. Where no process
    left any data there is no report, which is said and is no error.
    """
    measured = sorted(map(str, directory.glob("coverage-*")))
    if not measured:
        sys.stdout.write("No process left coverage data to report.\n")
        return ""
    try:
        _print_combined(measured)
    except Exception as error:  # noqa: BLE001 - whatever stops the report, the run has yet to name what failed
        traceback.print_exc(file=sys.stdout)
        return f"{type(error).__name__}: {error}"
    return ""


def _print_combined(measured: Sequence[str]) -> None:
    combined = Coverage()
    combined.combine(measured)
    combined.save()
    combined.report(show_missing=True)
