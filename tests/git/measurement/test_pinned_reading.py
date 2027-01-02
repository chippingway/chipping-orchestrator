# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a count is pinned to: two frozen ids, and the candidate's own tree.

Both halves are checked by planting what an agent can really plant. The base
moves under the adjudication and the branch takes it in, so a reading that
consulted `<remote>/<base>` instead of the recorded id would report a different
number for a candidate whose commits never changed. And what decides "binary"
-- an uncommitted attributes file, a size threshold in the shared config, a
diff driver, an `info/attributes` -- is written where the work is done, since
whether an override on the command line reaches one of those is not a thing a
mock can answer.
"""
from __future__ import annotations

import os
import threading
import unittest
from pathlib import Path
from types import MappingProxyType
from unittest.mock import patch

from orchestrator.git.measurement import additions, commits
from orchestrator.git.measurement.models import MeasurementFailure
from tests.git.measurement import measurement_test_support as _support
from tests.support.git import run_git

_FEATURE_PATH = "feature.py"
_ATTRIBUTES_PATH = ".gitattributes"

# The two lines of work each case commits, so the count that must survive
# whatever was planted is the same one throughout.
_TWO_LINES = "one\ntwo\n"

# What the base gains while an adjudication is in flight, sized so the two
# readings of the same candidate cannot be confused for each other.
_THREE_LINES = "one\ntwo\nthree\n"

# What the candidate itself adds, and what a reading from the frozen base
# covers once the branch has taken the advanced base in.
_TWO_LINE_COUNT = 2
_WITH_THE_BASE_TAKEN_IN = 5

# What an agent can write beside its work to have every path in the candidate
# report as binary: attributes it never commits, a threshold below the size of
# any real file, and a driver the repository's own config declares binary.
_HIDE_EVERYTHING = "* -diff\n"
_CONFIG = "config"
_BIG_FILE_THRESHOLD = (_CONFIG, "core.bigFileThreshold", "1")
_BINARY_DRIVER = (_CONFIG, "diff.sneaky.binary", "true")
_HISTOGRAM_ALGORITHM = (_CONFIG, "diff.algorithm", "histogram")

# One path's content before and after a change git's algorithms disagree
# about: the repeated lines can be paired up more than one way, and which
# pairing is chosen decides how many lines count as added. `myers` -- the
# default, and what this reading names -- makes it four; `histogram` makes it
# seven, for the same two commits.
_AMBIGUOUS_PATH = "ambiguous.txt"
_AMBIGUOUS_BEFORE = "d\nd\nb\nb\nd\nb\na\nd\nc\nb\na\na\nd\n"
_AMBIGUOUS_AFTER = "b\na\nd\nb\nb\nb\na\nd\na\nc\nb\na\nb\nd\n"
_MYERS_ADDITIONS = 4

# What local settings decide about which moved files git finds: whether it
# looks at all, whether it searches every unchanged file for a copy, how many
# files it gives up past, and how alike two files of one name have to be. Git
# refuses the last value outright where it reads it, so a reading that did
# would fail.
_RENAME_SETTINGS = (
    ("diff.renames", "false"),
    ("diff.renames", "copies"),
    ("diff.renameLimit", "1"),
)
_BASENAME_FACTOR_ENV = "GIT_BASENAME_FACTOR"
_REFUSED_BASENAME_FACTOR = "200"

# Two files a candidate moves with one line of each rewritten, and one it
# keeps and copies.
_MOVED_BEFORE = MappingProxyType({
    "old/first.txt": _support.distinct_lines("first"),
    "old/second.txt": _support.distinct_lines("second"),
})
_MOVED_AFTER = MappingProxyType({
    "new/alpha.txt": _support.edited(_support.distinct_lines("first"), 1),
    "new/beta.txt": _support.edited(_support.distinct_lines("second"), 1),
    "new/copy.txt": _support.distinct_lines("kept"),
})
_KEPT = MappingProxyType({"kept.txt": _support.distinct_lines("kept")})
_MOVED_ADDITIONS = 2 + _support.DISTINCT_LINES

# Files of one text, and as many edits of it that all land under the name of the
# first. Past four alike git no longer weighs each against every new path, and
# hands the one of that name to several.
_TWINS_BEFORE = MappingProxyType({
    f"old/{number}.txt": _support.distinct_lines("twin") for number in range(6)
})
_TWINS_AFTER = MappingProxyType({
    f"new/{number}/0.txt": _support.edited(_support.distinct_lines("twin"), number)
    for number in range(6)
})

# Attributes naming the moved files' old paths in another case: binary, where
# matching ignores it, and then there is no edit to count.
_OTHER_CASE_ATTRIBUTES = "OLD/*.TXT -diff\n"

# The attribute source git reads from the environment, which outranks every
# pin a command line can carry.
_ATTR_SOURCE_ENV = "GIT_ATTR_SOURCE"

# The file git reads a shallow boundary from, where the environment names one
# in place of the repository's own.
_SHALLOW_FILE_ENV = "GIT_SHALLOW_FILE"

# How long a reading that must not open what it inspects is given before the
# test calls it blocked. A FIFO nobody writes to holds an `open` forever, so
# the failure this bounds is a hung tick rather than a wrong number.
_UNBLOCKED_SECONDS = 20


class FrozenBaseTest(unittest.TestCase):
    """The id frozen for the attempt decides the count, not the live base."""

    def setUp(self) -> None:
        self._repo = _support.CandidateRepo()
        self._repo.prepare(self)

    def test_the_frozen_base_decides_the_count(self) -> None:
        # The base moves under a long adjudication, and a branch that takes the
        # new commits in makes the two readings differ: measured from the
        # frozen id, everything between it and the candidate counts; measured
        # from whatever `<remote>/<base>` names now, only the candidate's own
        # work does. The remote-tracking ref really advances here, so a reading
        # that consulted it instead of the record would report the smaller
        # number for a candidate whose commits never changed.
        frozen = commits._freeze_base_commit(
            self._repo.spec, self._repo.worktree,
        )
        advanced = self._repo.advance_base_from_elsewhere(_THREE_LINES)
        self._repo.take_in_advanced_base()
        candidate = self._repo.commit({_FEATURE_PATH: _TWO_LINES})

        self.assertNotEqual(frozen.sha, advanced)
        self.assertEqual(self._local_base_ref(), advanced)
        self.assertEqual(
            self._count_from(frozen.sha, candidate), _WITH_THE_BASE_TAKEN_IN,
        )
        self.assertEqual(
            self._count_from(advanced, candidate), _TWO_LINE_COUNT,
        )

    def _local_base_ref(self) -> str:
        """What `refs/remotes/<remote>/<base>` names in the shared store."""
        return run_git(
            "rev-parse",
            f"refs/remotes/{_support.ORIGIN_REMOTE}/{_support.BASE_BRANCH}",
            cwd=self._repo.clone,
        ).strip()

    def _count_from(self, base: str, candidate: str) -> int:
        """What the candidate adds when measured from the given base id."""
        return additions._count_added_lines(
            self._repo.worktree, base, candidate,
        ).additions


class ShallowHistoryTest(unittest.TestCase):
    """Where the range starts is decided by the history there is, not by a boundary set on it."""

    def setUp(self) -> None:
        self._repo = _support.CandidateRepo()
        self._repo.prepare(self)

    def test_a_shallow_boundary_decides_nothing(self) -> None:
        base, candidate, boundary = self._moved_beside_a_merge()

        self._assert_counted_alike(base, candidate, boundary)
        boundary.rename(self._repo.clone / ".git" / "shallow")
        self._assert_counted_alike(base, candidate, boundary)

    def test_a_shallow_clone_is_counted(self) -> None:
        # The history past its boundary is not there, which is no reason to
        # call a candidate whose whole range is there unmeasurable. Nor is it
        # one to take a boundary the clone does not record.
        self._repo.commit(_KEPT)
        shallow = self._repo.clone.parent / "shallow"
        run_git(
            "clone", "--quiet", "--depth", "1", self._repo.worktree.as_uri(), str(shallow),
            cwd=self._repo.clone,
        )
        self._repo.worktree = shallow

        self._assert_counted_alike(*self._moved_beside_a_merge())

    def _moved_beside_a_merge(self) -> tuple[str, str, Path]:
        """A base and a candidate that moves files, and a boundary that hides where they part.

        The base takes the moved files in through a merge, and the boundary is
        on that side of it, so it cuts their commit out of what the two share.
        The move is then of files the range never had.
        """
        root = _support.head_of(self._repo.worktree)
        fork = self._repo.commit(_MOVED_BEFORE)
        candidate = self._repo.commit(_MOVED_AFTER, removed=_MOVED_BEFORE)
        merged = self._commit_on(fork, {"left.txt": _TWO_LINES})
        self._commit_on(root, {"right.txt": _TWO_LINES})
        run_git("merge", "--quiet", "--no-edit", merged, cwd=self._repo.worktree)
        boundary = self._repo.clone.parent / "boundary"
        boundary.write_text(f"{root}\n{merged}\n")
        return _support.head_of(self._repo.worktree), candidate, boundary

    def _assert_counted_alike(self, base: str, candidate: str, boundary: Path) -> None:
        """The moves count by their edits, with this boundary in the environment and without."""
        for inherited in ({}, {_SHALLOW_FILE_ENV: str(boundary)}):
            with self.subTest(inherited=inherited), patch.dict(os.environ, inherited):
                measured = additions._count_added_lines(self._repo.worktree, base, candidate)

                self.assertEqual(measured.additions, _MOVED_ADDITIONS)

    def _commit_on(self, start: str, written) -> str:
        """Commit these files on top of the given commit, and stay there."""
        run_git("switch", "--quiet", "--detach", start, cwd=self._repo.worktree)
        return self._repo.commit(written)


class PinnedDiffInputTest(unittest.TestCase):
    """What decides the count comes from the commit, or the count is refused."""

    def setUp(self) -> None:
        self._repo = _support.CandidateRepo()
        self._repo.prepare(self)
        self._base = _support.head_of(self._repo.clone)
        self._candidate = self._repo.commit({_FEATURE_PATH: _TWO_LINES})

    def test_uncommitted_attributes_decide_nothing(self) -> None:
        # Left to itself git reads `.gitattributes` out of the WORKING TREE, so
        # an uncommitted `* -diff` beside the work would have this candidate
        # measure as zero while the pull request a human reads shows the text.
        (self._repo.worktree / _ATTRIBUTES_PATH).write_text(_HIDE_EVERYTHING)

        measured = additions._count_added_lines(
            self._repo.worktree, self._base, self._candidate,
        )

        self.assertEqual(measured.additions, _TWO_LINE_COUNT)

    def test_a_planted_size_threshold_decides_nothing(self) -> None:
        # `core.bigFileThreshold` lives in the config the agent's worktree
        # shares, and below the size of any real file it makes every path in
        # the candidate binary.
        run_git(*_BIG_FILE_THRESHOLD, cwd=self._repo.worktree)

        measured = additions._count_added_lines(
            self._repo.worktree, self._base, self._candidate,
        )

        self.assertEqual(measured.additions, _TWO_LINE_COUNT)

    def test_an_inherited_attr_source_decides_nothing(self) -> None:
        # `GIT_ATTR_SOURCE` names the tree attributes are read from and beats
        # the `attr.tree` config, so a value this process inherited would
        # decide the reading over any pin on the command line. Pointed at a
        # tree that hides everything, it would report this candidate as a
        # successful zero.
        hostile = self._repo.commit({_ATTRIBUTES_PATH: _HIDE_EVERYTHING})

        with patch.dict(os.environ, {_ATTR_SOURCE_ENV: hostile}):
            measured = additions._count_added_lines(
                self._repo.worktree, self._base, self._candidate,
            )

        self.assertEqual(measured.additions, _TWO_LINE_COUNT)

    def test_a_configured_algorithm_decides_nothing(self) -> None:
        # The algorithms pair a change with repeated lines in it differently,
        # and they differ by whole lines. Left to `diff.algorithm`, the same
        # two commits measure differently on two hosts -- and a `git config`
        # beside the work retunes the ceiling from below it.
        opening = self._repo.commit({_AMBIGUOUS_PATH: _AMBIGUOUS_BEFORE})
        candidate = self._repo.commit({_AMBIGUOUS_PATH: _AMBIGUOUS_AFTER})
        run_git(*_HISTOGRAM_ALGORITHM, cwd=self._repo.worktree)

        measured = additions._count_added_lines(
            self._repo.worktree, opening, candidate,
        )

        self.assertTrue(measured.is_measured)
        self.assertEqual(measured.additions, _MYERS_ADDITIONS)

    def test_a_repository_binary_driver_refuses(self) -> None:
        # A driver the repository's own config declares binary turns a path
        # binary the moment any attribute assigns it -- including one the
        # candidate committed, which the pinned tree honours by design. And
        # `GIT_CONFIG` has `git config` read another file, while a diff goes on
        # reading the repository's.
        run_git(*_BINARY_DRIVER, cwd=self._repo.worktree)
        for inherited in ({}, {"GIT_CONFIG": os.devnull}):
            with self.subTest(inherited=inherited), patch.dict(os.environ, inherited):
                measured = additions._count_added_lines(
                    self._repo.worktree, self._base, self._candidate,
                )

                self.assertEqual(measured.failure, MeasurementFailure.DIFF_UNPINNABLE)
                self.assertEqual(
                    (measured.base_sha, measured.candidate_sha),
                    (self._base, self._candidate),
                )


class RenameSettingsTest(unittest.TestCase):
    """Which files moved is decided by the reading, and by no setting around it."""

    def setUp(self) -> None:
        self._repo = _support.CandidateRepo()
        self._repo.prepare(self)

    def test_rename_settings_decide_nothing(self) -> None:
        # Which files moved is asked for with a threshold, a limit, and a place
        # to look of the reading's own, so a checkout that turns detection off,
        # widens it, or starves it counts the two edits and the copy like any
        # other.
        opening = self._repo.commit({**_MOVED_BEFORE, **_KEPT})
        candidate = self._repo.commit(_MOVED_AFTER, removed=_MOVED_BEFORE)
        for planted in _RENAME_SETTINGS:
            with self.subTest(planted=planted):
                run_git(_CONFIG, *planted, cwd=self._repo.worktree)

                self.assertEqual(
                    self._additions_from(opening, candidate), _MOVED_ADDITIONS,
                )
        with patch.dict(os.environ, {_BASENAME_FACTOR_ENV: _REFUSED_BASENAME_FACTOR}):
            self.assertEqual(
                self._additions_from(opening, candidate), _MOVED_ADDITIONS,
            )

    def test_a_configured_order_decides_nothing(self) -> None:
        # Six deleted files hold one text, and six edits of it land under the
        # name of one of them. Git hands that one file to several of the six,
        # and lists them in the order the config gives.
        opening = self._repo.commit(_TWINS_BEFORE)
        candidate = self._repo.commit(_TWINS_AFTER, removed=_TWINS_BEFORE)
        order = self._repo.clone.parent / "order"
        run_git(_CONFIG, "diff.orderFile", str(order), cwd=self._repo.worktree)
        for listed_first in ("", "new/5/*\nnew/4/*\n"):
            with self.subTest(listed_first=listed_first):
                order.write_text(listed_first)

                self.assertEqual(
                    self._additions_from(opening, candidate),
                    _support.DISTINCT_LINES * len(_TWINS_AFTER),
                )

    def test_the_case_of_a_path_is_never_ignored(self) -> None:
        # `core.ignoreCase` is written by the clone and differs between file
        # systems, and it decides which committed attributes a path takes.
        opening = self._repo.commit({
            **_MOVED_BEFORE, **_KEPT, _ATTRIBUTES_PATH: _OTHER_CASE_ATTRIBUTES,
        })
        candidate = self._repo.commit(_MOVED_AFTER, removed=_MOVED_BEFORE)
        for ignored in ("false", "true"):
            with self.subTest(ignored=ignored):
                run_git(_CONFIG, "core.ignoreCase", ignored, cwd=self._repo.worktree)

                self.assertEqual(
                    self._additions_from(opening, candidate), _MOVED_ADDITIONS,
                )

    def _additions_from(self, base: str, candidate: str) -> int | None:
        """What the candidate adds over the given base, in this checkout."""
        return additions._count_added_lines(
            self._repo.worktree, base, candidate,
        ).additions


class PlantedAttributesFileTest(unittest.TestCase):
    """`info/attributes` is inspected, never opened, and never followed."""

    def setUp(self) -> None:
        self._repo = _support.CandidateRepo()
        self._repo.prepare(self)
        self._base = _support.head_of(self._repo.clone)
        self._candidate = self._repo.commit({_FEATURE_PATH: _TWO_LINES})
        self._planted = self._repo.clone / ".git" / "info" / "attributes"
        self._planted.parent.mkdir(parents=True, exist_ok=True)

    def test_a_file_with_attributes_in_it_refuses(self) -> None:
        # Not config, so nothing on the command line overrides it, and it
        # outranks the pinned tree. A reading nobody can pin refuses rather
        # than reporting a zero.
        self._planted.write_text(_HIDE_EVERYTHING)

        measured = self._measure()

        self.assertEqual(measured.failure, MeasurementFailure.DIFF_UNPINNABLE)
        self.assertIsNone(measured.additions)

    def test_a_symlink_is_refused_not_followed(self) -> None:
        # The path is one the agent can create, so what sits there need not be
        # a file at all. Followed, this link answers for an empty file and the
        # measurement proceeds on a repository whose attributes it never saw --
        # and a link to `/dev/zero` would answer forever.
        empty = self._repo.clone / "empty-attributes"
        empty.write_text("")
        os.symlink(empty, self._planted)

        measured = self._measure()

        self.assertEqual(measured.failure, MeasurementFailure.DIFF_UNPINNABLE)

    def test_a_fifo_is_refused_without_blocking(self) -> None:
        # A FIFO nobody writes to holds an `open` forever, which would take the
        # tick with it. Nothing here opens the path: the entry is stat-ed, and
        # what is not a regular file is refused on the spot.
        os.mkfifo(self._planted)
        measured = []

        reader = threading.Thread(
            target=lambda: measured.append(self._measure()), daemon=True,
        )
        reader.start()
        reader.join(timeout=_UNBLOCKED_SECONDS)

        self.assertTrue(measured, "the measurement blocked on a FIFO")
        self.assertEqual(
            measured[0].failure, MeasurementFailure.DIFF_UNPINNABLE,
        )

    def _measure(self):
        """What the count makes of this world's planted entry."""
        return additions._count_added_lines(
            self._repo.worktree, self._base, self._candidate,
        )
