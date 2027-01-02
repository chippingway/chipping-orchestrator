# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a count asks git for, and what an answer it cannot use leaves it with.

Git is stubbed here because what these cases need cannot be arranged with a
commit: a diff that will not run, and a record this build cannot account for.
What git really reports for a candidate is `test_additions.py`'s.
"""
from __future__ import annotations

import errno
import os
import subprocess
import unittest
from functools import partial
from pathlib import Path
from types import MappingProxyType
from unittest.mock import patch

from orchestrator.git import commands, streaming
from orchestrator.git.measurement import additions
from orchestrator.git.measurement.models import MeasurementFailure

_WORKTREE = Path("/tmp/orchestrator-test-measurement-additions")
_BASE_SHA = "1111111111111111111111111111111111111111"
_CANDIDATE_SHA = "2222222222222222222222222222222222222222"
_GIT_FAILURE = 128

# The argument a case hands `_count_over` its own reader of the blobs through.
_BATCH = "batch"

# What the two diffs of one reading ask for over the same range: every path on
# its own, and each new path beside the file it came from.
_LISTINGS = ((), ("--find-copies=50%", "-l4000"))


def _report(*fields: str) -> bytes:
    """A NUL-delimited report over the given fields."""
    return "".join(f"{field}\0" for field in fields).encode()


_OLD = "old/source.py"
_NEW = "new/source.py"
_LISTED_PAIR = (":100644 100644 aa bb R090", _OLD, _NEW)
_EDITED = "1\t1\t"

# One file of four lines moved with one of them rewritten, as each of the two
# diffs reports it.
_PAIRED = _report(*_LISTED_PAIR, _EDITED, _OLD, _NEW)
_MOVED = (
    _report(
        ":000000 100644 00 bb A", _NEW, ":100644 000000 aa 00 D", _OLD,
        f"4\t0\t{_NEW}", f"0\t4\t{_OLD}",
    ),
    _PAIRED,
)

# The candidate's tree, which the move is held against with the files the diff
# names, and what each blob of the two holds.
_TREE = _report(f"100644 blob bb\t{_NEW}", "100644 blob cc\tkept.py", "160000 commit dd\tlibrary")
_TEXTS = MappingProxyType({
    b"aa": b"one\ntwo\nthree\nfour\n",
    b"bb": b"one\ntwo\nthree\nfive\n",
    b"cc": b"one\n",
})

_LISTED = (":100644 100644 aa bb M", _NEW)

# Reports no total can be taken from, whichever diff they answer. The pair whose
# destination is missing, and the record naming no path, would each be whole
# again with the records behind them read as their paths.
_UNREADABLE_REPORTS = (
    ("a record short of a field", _report(*_LISTED, f"4\t{_NEW}")),
    ("a count that is no number", _report(*_LISTED, f"many\t0\t{_NEW}")),
    ("a negative count", _report(*_LISTED, f"-2\t0\t{_NEW}")),
    ("no count at all", _report(*_LISTED, f"\t\t{_NEW}")),
    ("lines added to binary content", _report(*_LISTED, f"4\t-\t{_NEW}")),
    ("lines deleted from binary content", _report(*_LISTED, f"-\t4\t{_NEW}")),
    ("a record naming no path", _report(*_LISTED, "1\t0\t", "2000\t0\tb", "2000\t0\tc")),
    ("a pair naming no destination", _report(*_LISTED_PAIR, _EDITED, _OLD)),
    ("a pair half binary", _report(*_LISTED_PAIR, "1\t-\t", _OLD, _NEW)),
    ("a status git does not write", _report(":100644 100644 aa bb Q", _NEW, f"4\t0\t{_NEW}")),
    ("a path listed and not counted", _report(*_LISTED)),
    ("a path counted and not listed", _report(f"4\t0\t{_NEW}")),
    ("a path counted in place of another", _report(*_LISTED, f"4\t0\t{_OLD}")),
    ("a report cut short", _PAIRED[:-1]),
)

# Reports that are whole and answer something else: a pair among the paths
# asked for on their own, and a move onto a path that listing never counted.
_MISPLACED_REPORTS = (
    (0, _PAIRED),
    (1, _report(*_LISTED_PAIR[:2], "elsewhere.py", _EDITED, _OLD, "elsewhere.py")),
)


def _clean_probe(*args: str, cwd: Path, **_kwargs) -> subprocess.CompletedProcess:
    """What the probes ahead of the diffs answer where nothing was planted."""
    if args[0] == "config":
        return subprocess.CompletedProcess(args, 1, stdout="")
    attributes = cwd / ".git" / "info" / "attributes"
    return subprocess.CompletedProcess(args, 0, stdout=str(attributes))


def _batch(
    *_args: str, stdin_bytes: bytes, consume, cut: int = 0, **_kwargs,
) -> subprocess.CompletedProcess:
    """Hand over the blobs asked for the way `cat-file --batch` does, short of the last `cut` bytes."""
    asked = {blob: _TEXTS[blob] for blob in stdin_bytes.split()}
    answer = b"".join(
        b"%s blob %d\n%s\n" % (blob, len(text), text) for blob, text in asked.items()
    )
    consume(answer[:len(answer) - cut])
    return subprocess.CompletedProcess((), 0)


def _missing_batch(*_args: str, stdin_bytes: bytes, consume, **_kwargs) -> subprocess.CompletedProcess:
    """Answer as `cat-file --batch` does for blobs the store does not hold, exiting 0."""
    consume(b"".join(b"%s missing\n" % blob for blob in stdin_bytes.split()))
    return subprocess.CompletedProcess((), 0)


def _failed_batch(*_args: str, **_kwargs) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess((), _GIT_FAILURE)


# What git can answer for the files a move is held against, and leave it
# unproved: each way its listing of the tree can fall short, and each way its
# blobs can.
_UNREAD_FILES = (
    ("a listing that fails", MappingProxyType({"failing_at": len(_LISTINGS)})),
    ("a listing of another form", MappingProxyType({"tree": _report("kept.py")})),
    ("a listing cut short", MappingProxyType({"tree": _TREE[:-1]})),
    ("a read that fails", MappingProxyType({_BATCH: _failed_batch})),
    ("a blob the store does not hold", MappingProxyType({_BATCH: _missing_batch})),
    ("a blob cut short", MappingProxyType({_BATCH: partial(_batch, cut=2)})),
    ("a blob without the newline behind it", MappingProxyType({_BATCH: partial(_batch, cut=1)})),
    ("no room for what is read", MappingProxyType({_BATCH: OSError(errno.ENOSPC, "No space")})),
    ("no memory for what is read", MappingProxyType({_BATCH: MemoryError()})),
)


def _count_over(*reports: bytes, failing_at: int | None = None, tree: bytes = _TREE, batch=_batch):
    """The measurement where git answers its diffs with these, and the diffs it was asked for."""
    answers = [
        subprocess.CompletedProcess(
            (), _GIT_FAILURE if position == failing_at else 0, report, b"fatal: bad object",
        )
        for position, report in enumerate((*reports, tree))
    ]
    with patch.object(
        commands, "_git_hardened", side_effect=_clean_probe,
    ), patch.object(
        commands, "_git_hardened_bytes", side_effect=answers,
    ) as diffs, patch.object(streaming, "_git_hardened_streamed", side_effect=batch):
        measured = additions._count_added_lines(_WORKTREE, _BASE_SHA, _CANDIDATE_SHA)
        return measured, diffs.call_args_list[:len(reports)]


class CountFailureTest(unittest.TestCase):
    """A reading that could not be taken is never a count of zero."""

    def test_the_prospective_range_is_asked_for(self) -> None:
        # Three-dot, so a base that moved on since the branch forked is not
        # read as work this branch did; `-z` and `--numstat` so each path is
        # one countable record, and whole object ids so one blob is known as
        # one. Every diff is over the same range and the same pins: submodules,
        # the user attributes file, the threshold above which git stops looking
        # for lines, the case of a path, the algorithm that pairs a change up,
        # and the directory the diff is held to decide which paths have lines
        # and how many, and none of them may be left to the checkout.
        _measured, diffs = _count_over(*_MOVED)

        self.assertEqual(
            [asked.args for asked in diffs],
            [
                (
                    "-c", f"core.attributesFile={os.devnull}",
                    "-c", "core.bigFileThreshold=512m",
                    "-c", "core.ignoreCase=false",
                    "diff", "--raw", "--numstat", "--no-abbrev", "--no-renames", "-z",
                    *listing,
                    "--ignore-submodules=none", "--diff-algorithm=myers",
                    "--no-relative",
                    f"{_BASE_SHA}...{_CANDIDATE_SHA}",
                )
                for listing in _LISTINGS
            ],
        )
        # And the settings a `-c` cannot win: `GIT_ATTR_SOURCE` outranks the
        # `attr.tree` config, so an inherited one would name the tree the
        # attributes come from, and the system-wide attributes and a shallow
        # boundary answer to no config key at all.
        pinned = {
            "GIT_ATTR_SOURCE": _CANDIDATE_SHA,
            "GIT_ATTR_NOSYSTEM": "1",
            "GIT_SHALLOW_FILE": os.devnull,
        }
        for asked in diffs:
            self.assertEqual(asked.kwargs, {"cwd": _WORKTREE, "env_extra": pinned})

    def test_a_failed_diff_carries_both_commits(self) -> None:
        # Any diff failing is the reading failing: a count taken without asking
        # which files moved is not the one the ceiling is held to.
        for failing_at, listing in enumerate(_LISTINGS):
            with self.subTest(diff=listing):
                measured, _diffs = _count_over(*_MOVED, failing_at=failing_at)

                self._assert_refused(measured, MeasurementFailure.DIFF_FAILED)

    def test_an_unread_record_refuses_the_count(self) -> None:
        # A partial total looks exactly like a whole one, and would be
        # adjudicated as though a reviewer had seen the paths it skipped.
        self.assertEqual(_count_over(*_MOVED)[0].additions, 1)
        for defect, report in _UNREADABLE_REPORTS:
            for position, listing in enumerate(_LISTINGS):
                with self.subTest(defect=defect, diff=listing):
                    self._assert_unreadable_with(position, report)
        for position, report in _MISPLACED_REPORTS:
            with self.subTest(defect="misplaced", diff=_LISTINGS[position]):
                self._assert_unreadable_with(position, report)

    def test_an_unread_file_refuses_the_count(self) -> None:
        # Whether another file is as near a moved one is asked of the contents,
        # so a tree or a file that cannot be read whole leaves the move unproved.
        for defect, answered in _UNREAD_FILES:
            with self.subTest(defect=defect):
                measured, _diffs = _count_over(*_MOVED, **answered)

                self._assert_refused(measured, MeasurementFailure.DIFF_UNREADABLE)

    def test_an_empty_diff_is_a_measured_zero(self) -> None:
        # The one reading that legitimately totals nothing: a candidate whose
        # commits change nothing against the base. It is a measurement, not a
        # failure, and the record says so.
        measured, _diffs = _count_over(*(b"" for _listing in _LISTINGS))

        self.assertTrue(measured.is_measured)
        self.assertEqual(measured.additions, 0)

    def _assert_unreadable_with(self, position: int, report: bytes) -> None:
        """This report in place of one readable answer leaves no count."""
        reports = list(_MOVED)
        reports[position] = report
        measured, _diffs = _count_over(*reports)

        self._assert_refused(measured, MeasurementFailure.DIFF_UNREADABLE)

    def _assert_refused(self, measured, failure: MeasurementFailure) -> None:
        """No count, the reason for it, and both frozen commits."""
        self.assertEqual(measured.failure, failure)
        self.assertIsNone(measured.additions)
        self.assertFalse(measured.is_measured)
        self.assertEqual(
            (measured.base_sha, measured.candidate_sha), (_BASE_SHA, _CANDIDATE_SHA),
        )
