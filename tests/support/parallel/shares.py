# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which test files a parallel run takes, and which of its processes runs each.

The files are found by name rather than by collecting the suite first, which
would cost every run the import of every test module once more. So the names
here are pytest's own default `python_files`, and
`tests/repository/test_parallel_run.py` holds what the processes collect to
what one `pytest` collects.

Only `tests/` is ever walked: a path outside it is refused, which keeps the
run out of the operator-owned `analytics-db/data/`.
"""
from __future__ import annotations

from argparse import ArgumentTypeError
from collections.abc import Iterable
from itertools import chain
from pathlib import Path

TESTS_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = TESTS_ROOT.parent

_TEST_FILES = ("test_*.py", "*_test.py")

# How many shares the files are dealt into for each process running at a time.
# A process that ends its share takes the next, so the others work on while one
# is held by a long file, as the sweep importing every module holds its own.
_SHARES_PER_PROCESS = 4
# The files a share holds at least before the files are dealt any finer, since
# starting a pytest process costs about what a few files do.
_SMALLEST_SHARE = 4

type Share = tuple[Path, ...]


def under_tests(named: str) -> Path:
    """The path `named` on the command line, refused unless it exists under `tests/`."""
    path = Path(named).resolve()
    if not path.exists():
        raise ArgumentTypeError(f"{named} does not exist; a test is run by its ID with pytest itself")
    if not path.is_relative_to(TESTS_ROOT):
        raise ArgumentTypeError(f"{named} is not under {TESTS_ROOT}")
    return path


def test_files(paths: Iterable[Path], ignored: Iterable[Path]) -> Share:
    """Each test file at or under `paths`, once and in order, leaving out what is at or under `ignored`."""
    found = set(chain.from_iterable(map(_found_at, paths)))
    for left_out in ignored:
        found.difference_update(_found_at(left_out))
    return tuple(sorted(found))


def split(modules: Share, at_once: int) -> tuple[Share, ...]:
    """`modules` dealt into shares, none of them empty, for processes running `at_once` at a time.

    Neighbours go to different shares, since the files of one package tend to
    cost alike. The same files always make the same shares, so a failure that
    depends on what ran before it is rerun by giving pytest the same share.
    """
    files = len(modules)
    finest = min(at_once * _SHARES_PER_PROCESS, files // _SMALLEST_SHARE)
    count = max(finest, min(at_once, files))
    return tuple(modules[first::count] for first in range(count))


def _found_at(path: Path) -> Iterable[Path]:
    """The file at `path`, whatever its name, as pytest takes one it is given, or the test files under it."""
    if path.is_file():
        return (path,)
    return chain.from_iterable(map(path.rglob, _TEST_FILES))
