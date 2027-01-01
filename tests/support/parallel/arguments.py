# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The command line of a parallel run."""
from __future__ import annotations

import argparse
import os
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from tests.support.parallel.shares import TESTS_ROOT, under_tests


class Asked(argparse.Namespace):
    """What one command line asks for."""

    paths: list[Path]
    ignore: list[Path]
    processes: int
    cov: str | None
    collect_only: bool


def read(arguments: Sequence[str] | None) -> Asked:
    """What `arguments`, the command's own where None, ask for."""
    parser = argparse.ArgumentParser(
        prog="python -m tests.support.parallel",
        description="Run the suite, or the test paths given, over several pytest processes at once.",
    )
    parser.add_argument(
        "paths", nargs="*", metavar="PATH", type=under_tests, default=[TESTS_ROOT],
        help="a directory or file under tests/, all of it where none is given",
    )
    parser.add_argument(
        "--ignore", action="append", metavar="PATH", type=under_tests, default=[],
        help="leave out the tests at or under PATH",
    )
    parser.add_argument(
        "--processes", type=_at_least_one, metavar="N", default=os.cpu_count() or 1,
        help="how many processes run at a time, one per CPU unless given",
    )
    parser.add_argument("--cov", metavar="SOURCE", help="measure SOURCE and print one report")
    parser.add_argument("--collect-only", action="store_true", help="name each test without running it")
    return cast("Asked", parser.parse_args(arguments, Asked()))


def _at_least_one(written: str) -> int:
    count = int(written)
    if count < 1:
        raise argparse.ArgumentTypeError(f"{written} is no number of processes")
    return count
