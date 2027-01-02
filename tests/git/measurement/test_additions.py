# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one candidate is measured to add, over real commits.

The questions are git's own: what `--numstat` says about a path it calls
binary, which deleted file it pairs a new one with, and what a record naming a
path with a tab in it comes back as. What the reading is pinned against is in
`test_pinned_reading.py`, and what an answer it cannot use leaves it with in
`test_count_failures.py`.
"""
from __future__ import annotations

import unittest
from types import MappingProxyType
from unittest.mock import patch

from orchestrator.git.measurement import additions, commits
from orchestrator.git.measurement.models import FrozenCommit, MeasurementFailure
from tests.git.measurement import measurement_test_support as _support

_FEATURE_PATH = "feature.py"
_MOVED_PATH = "moved/legacy.py"

# A path with a tab in it, which is a legal filename and arrives from `-z`
# unquoted -- so the record naming it carries a separator inside its last
# field. And two that are one path to a reader that folds a carriage return
# into a newline.
_TABBED_PATH = "tab\tname.txt"
_NEWLINE_PATH = "line\nname.txt"
_CARRIAGE_RETURN_PATH = "line\rname.txt"

# One line of a transport's own stderr, the way a failing end hands it up.
_TRANSPORT_DETAIL = (
    "fatal: could not read Username for 'https://github.com': "
    "terminal prompts disabled"
)

# The two ends a measurement can stop at, each with the reason it stops for.
_STOPPING_ENDS = (
    ("_freeze_base_commit", MeasurementFailure.BASE_UNREADABLE),
    ("_prove_candidate_commit", MeasurementFailure.CANDIDATE_ABSENT),
)

# The two lines of work a case commits when what it is checking is not the
# content itself.
_TWO_LINES = "one\ntwo\n"

# Content git has to call binary: a NUL byte inside the first block is what
# decides it, and nothing about the path name does.
_BINARY_PAYLOAD = b"\x00\x01\x02not text at all\x00\xff"

# Four paths a size gate might be tempted to forgive, with what each adds. It
# forgives none of them: an exemption is a bypass anybody can move work into,
# and the number has to be reproducible from the diff a reviewer opens.
_UNFORGIVEN_PATHS = (
    ("package-lock.json", '{\n  "lockfileVersion": 3\n}\n', 3),
    ("dist/bundle.js", "var a=1;\nvar b=2;\n", 2),
    ("data/rows.csv", "id,name\n1,one\n2,two\n3,three\n", 4),
    ("vendor/library.js", "function vendored() {}\n", 1),
)

# A package a case moves with its test: modules that import each other by the
# path they are at, one that imports nothing, and a module that stays behind
# and imports the package.
_PACKAGE_BEFORE = "pkg.git"
_PACKAGE_AFTER = "pkg.workflow"
_PACKAGE = MappingProxyType({
    "pkg/git/attempt.py": f"from {_PACKAGE_BEFORE} import records\n{_support.distinct_lines('attempt')}",
    "pkg/git/records.py": _support.distinct_lines("records"),
    "tests/git/test_attempt.py": f"from {_PACKAGE_BEFORE} import attempt\n{_support.distinct_lines('test')}",
})
_IMPORTER = "pkg/engine.py"
_IMPORTER_TEXT = f"from {_PACKAGE_BEFORE} import attempt\n"

# Two moved files and the one that stays each have one import to rewrite.
_IMPORTS_REWRITTEN = 3

# A file a case moves or copies, one deleted beside it, one that stays, and the
# places they can land.
_SOURCE = "old/source.py"
_FIRST_SOURCE = "old/first_source.py"
_KEPT = "kept.py"
_SAME_NAME = "new/source.py"
_SAME_NAME_AGAIN = "new/again/source.py"
_SAME_FIRST_NAME = "new/first_source.py"
_FIRST_PLACE = "new/first.py"
_SECOND_PLACE = "new/second.py"

# How many of its lines a file rewrites to be no longer the same one.
_MOSTLY_NEW_LINES = 35


def _landed(package) -> dict[str, str]:
    """The package at the paths it moves to, its imports naming it there."""
    return {
        path.replace("/git/", "/workflow/"): text.replace(_PACKAGE_BEFORE, _PACKAGE_AFTER)
        for path, text in package.items()
    }


def _count(repo, base: str, candidate: str):
    """The measurement of one candidate against a world's frozen base."""
    return additions._count_added_lines(repo.worktree, base, candidate)


class AddedLineCountTest(unittest.TestCase):
    """Every path counts, and only lines do."""

    def setUp(self) -> None:
        self._repo = _support.CandidateRepo()
        self._repo.prepare(self)
        self._base = self._repo.base()

    def test_only_added_lines_are_counted(self) -> None:
        # A deletion is not a negative addition: the ceiling bounds what a
        # reviewer has to read, and removing a line is not reading one.
        self._repo.commit({_FEATURE_PATH: "one\ntwo\nthree\n"})
        candidate = self._repo.commit({_FEATURE_PATH: "one\nthree\nfour\n"})

        measured = _count(self._repo, self._base, candidate)

        self.assertTrue(measured.is_measured)
        self.assertEqual(measured.additions, 3)

    def test_binary_content_contributes_nothing(self) -> None:
        # git reports `-` for a path with no lines in it, and that is the
        # honest count: the path is in the diff, nothing was ruled out, there
        # is simply nothing textual to have added.
        candidate = self._repo.commit({
            "logo.png": _BINARY_PAYLOAD,
            _FEATURE_PATH: "one\ntwo\n",
        })

        self.assertEqual(_count(self._repo, self._base, candidate).additions, 2)

    def test_generated_and_vendored_paths_count(self) -> None:
        candidate = self._repo.commit({
            path: text for path, text, _ in _UNFORGIVEN_PATHS
        })

        self.assertEqual(
            _count(self._repo, self._base, candidate).additions,
            sum(lines for _, _, lines in _UNFORGIVEN_PATHS),
        )

    def test_every_legal_path_counts(self) -> None:
        # A tab is a legal byte in a filename and `-z` leaves it unquoted, so
        # the record naming it carries a separator in its path. Read as another
        # field, a perfectly ordinary file would refuse the whole count. Two
        # paths read as one would count one file and lose the other.
        candidate = self._repo.commit({
            _TABBED_PATH: _TWO_LINES,
            _NEWLINE_PATH: _TWO_LINES,
            _CARRIAGE_RETURN_PATH: "one\n",
        })

        measured = _count(self._repo, self._base, candidate)

        self.assertTrue(measured.is_measured)
        self.assertEqual(measured.additions, 5)

    def test_the_named_candidate_is_measured(self) -> None:
        # The record names a commit, and the retry after a crash has to measure
        # that one: a reading of HEAD would grow with every commit the branch
        # collected while the adjudication was in flight.
        first = self._repo.commit({_FEATURE_PATH: "one\ntwo\n"})
        self._repo.commit({"later.py": "three\nfour\nfive\n"})

        measured = _count(self._repo, self._base, first)

        self.assertEqual(measured.candidate_sha, first)
        self.assertEqual(measured.additions, 2)


class MovedFileCountTest(unittest.TestCase):
    """A file moved off a path the candidate deletes counts by its edit."""

    def setUp(self) -> None:
        self._repo = _support.CandidateRepo()
        self._repo.prepare(self)

    def test_a_pure_move_adds_nothing(self) -> None:
        base = self._repo.base()
        candidate = self._repo.move(_support.BASE_FILE, _MOVED_PATH)

        measured = _count(self._repo, base, candidate)

        self.assertTrue(measured.is_measured)
        self.assertEqual(measured.additions, 0)

    def test_a_moved_package_counts_its_edits(self) -> None:
        # Modules and their test land on new paths with their imports
        # rewritten, the module left behind is updated, and one file is new.
        before = {**_PACKAGE, _IMPORTER: _IMPORTER_TEXT}
        base = self._repo.commit(before)
        after = {**_landed(before), _FEATURE_PATH: "new\n"}
        candidate = self._repo.commit(after, removed=_PACKAGE)

        measured = _count(self._repo, base, candidate)

        self.assertEqual(measured.additions, _IMPORTS_REWRITTEN + 1)

    def test_an_unedited_binary_path_adds_nothing(self) -> None:
        # An attribute calls the old path binary and says nothing of the new
        # one, so git reports no lines for the pair. It is still one blob.
        base = self._repo.commit({
            "old/rows.dat": _support.distinct_lines("rows"),
            ".gitattributes": "*.dat -diff\n",
        })
        candidate = self._repo.move("old/rows.dat", "new/rows.txt")

        self.assertEqual(_count(self._repo, base, candidate).additions, 0)

    def test_a_binary_source_hides_no_text(self) -> None:
        # git pairs the two on their bytes and then reports the pair as binary,
        # because one side is: read as an edit of no lines, a whole text file
        # would be published uncounted.
        text = _support.distinct_lines("source")
        binary = f"\0{text}".encode()
        base = self._repo.commit({_SOURCE: binary})
        candidate = self._repo.commit({_SAME_NAME: text}, removed=(_SOURCE,))

        measured = _count(self._repo, base, candidate)

        self.assertEqual(measured.additions, _support.DISTINCT_LINES)


class OffsetLimitTest(unittest.TestCase):
    """What a deleted file offsets: one destination that carries its text on."""

    def setUp(self) -> None:
        self._repo = _support.CandidateRepo()
        self._repo.prepare(self)
        self._text = _support.distinct_lines("source")

    def test_a_copy_counts_in_full(self) -> None:
        # The source stays, edited or not, so the text is in the tree twice.
        for edited_lines in ((), (1,)):
            with self.subTest(edited_lines=edited_lines):
                kept = _support.edited(self._text, *edited_lines)

                self.assertEqual(
                    self._added_by({_SOURCE: kept, _SAME_NAME: self._text}, removed=()),
                    _support.DISTINCT_LINES + len(edited_lines),
                )

    def test_one_source_offsets_one_destination(self) -> None:
        # The destination that changes less is the move, one unedited before
        # any other. The other is a second copy of the text, and a reviewer has
        # all of it to read.
        further = _support.edited(self._text, 1, 2, 3)
        for edited_lines in ((4,), ()):
            with self.subTest(edited_lines=edited_lines):
                nearest = _support.edited(self._text, *edited_lines)

                self.assertEqual(
                    self._added_by({_FIRST_PLACE: further, _SECOND_PLACE: nearest}),
                    _support.DISTINCT_LINES + len(edited_lines),
                )

    def test_equally_near_destinations_count_in_full(self) -> None:
        for first, second in (
            (self._text, self._text),
            (_support.edited(self._text, 1), _support.edited(self._text, 2)),
        ):
            with self.subTest(identical=first == second):
                self.assertEqual(
                    self._added_by({_FIRST_PLACE: first, _SECOND_PLACE: second}),
                    _support.DISTINCT_LINES * 2,
                )

    def test_the_kept_file_name_settles_a_tie(self) -> None:
        self.assertEqual(
            self._added_by({_FIRST_PLACE: self._text, _SAME_NAME: self._text}),
            _support.DISTINCT_LINES,
        )

    def test_unrelated_text_is_never_offset(self) -> None:
        # A file as long as the one deleted, and one that keeps too little of
        # it to be the same file: both are text nobody has read.
        mostly_new = _support.edited(self._text, *range(_MOSTLY_NEW_LINES))
        for written in (_support.distinct_lines("unrelated"), mostly_new):
            with self.subTest(written=written.splitlines()[-1]):
                self.assertEqual(
                    self._added_by({_SAME_NAME: written}), _support.DISTINCT_LINES,
                )

    def _added_by(self, written, removed=(_SOURCE,)) -> int:
        """What a candidate writing these paths adds over a base holding the source alone."""
        left_over = [path for path in written if (self._repo.worktree / path).exists()]
        base = self._repo.commit({_SOURCE: self._text}, removed=left_over)
        candidate = self._repo.commit(written, removed=removed)
        return _count(self._repo, base, candidate).additions


class ContestedDestinationTest(unittest.TestCase):
    """A new path is a move only where no other file is as near either end of it."""

    def setUp(self) -> None:
        self._repo = _support.CandidateRepo()
        self._repo.prepare(self)
        self._text = _support.distinct_lines("source")
        self._siblings = {
            _FIRST_SOURCE: _support.edited(self._text, 1),
            _SOURCE: _support.edited(self._text, 2),
        }
        self._twins = dict.fromkeys(self._siblings, self._text)

    def test_a_name_or_a_nearer_text_settles_it(self) -> None:
        # One line from either of two deleted files, with a name of its own:
        # nothing says which of them it was, and it counts in full.
        nearer = _support.edited(self._siblings[_FIRST_SOURCE], 3)
        for landed, added in (
            ({_FIRST_PLACE: self._text}, _support.DISTINCT_LINES),
            ({_SAME_NAME: self._text}, 1),
            ({_FIRST_PLACE: nearer}, 1),
        ):
            with self.subTest(landed=tuple(landed), added=added):
                self.assertEqual(self._added_by(self._siblings, landed), added)

    def test_an_evenly_matched_group_counts_in_full(self) -> None:
        # As many files deleted as written, so git finds each new path a source
        # of its own. Either every source is as near both, or both are nearest
        # the same one.
        landed = {
            _FIRST_PLACE: _support.edited(self._text, 3),
            _SECOND_PLACE: _support.edited(self._text, 4),
        }
        one_nearer = {_FIRST_SOURCE: self._text, _SOURCE: _support.edited(self._text, 1, 2)}
        for before in (self._siblings, one_nearer):
            with self.subTest(one_nearer=before is one_nearer):
                self.assertEqual(
                    self._added_by(before, landed), _support.DISTINCT_LINES * 2,
                )

    def test_twins_are_each_moved_once(self) -> None:
        # Two deleted files hold one text. Where it lands no more than twice, no
        # unedited line is new whichever file it was, and a kept name says which
        # of them was edited on the way. Where it lands a third time, one of the
        # three is a copy, and nothing says which unless one is the nearer or
        # alone has a name that was deleted.
        edited = {_SAME_FIRST_NAME: self._text, _SAME_NAME: _support.edited(self._text, 1)}
        both_edited = {**edited, _SAME_FIRST_NAME: _support.edited(self._text, 2)}
        twice = dict.fromkeys((_FIRST_PLACE, _SECOND_PLACE), self._text)
        for landed, added in (
            (twice, 0),
            (edited, 1),
            ({**twice, "new/third.py": self._text}, _support.DISTINCT_LINES * 3),
            ({**twice, _SAME_NAME: self._text}, _support.DISTINCT_LINES * 2),
            (both_edited, 2),
            ({**both_edited, _FIRST_PLACE: self._text}, _support.DISTINCT_LINES * 2),
        ):
            with self.subTest(landed=tuple(landed)):
                self.assertEqual(self._added_by(self._twins, landed), added)

    def test_a_twin_nothing_else_claims_is_moved(self) -> None:
        # Two deleted files hold one text, and two new paths have the name of
        # one of them. That says nothing of the other, whose name only one path
        # has, unless an unedited file with a name of its own may be either, and
        # the edited ones are equally near what is left.
        rivals = {
            _SAME_NAME: _support.edited(self._text, 1),
            _SAME_NAME_AGAIN: _support.edited(self._text, 2),
        }
        named = {_SAME_FIRST_NAME: _support.edited(self._text, 3)}
        unedited = {_FIRST_PLACE: self._text}
        for landed, added in (
            ({**rivals, **named}, _support.DISTINCT_LINES * 2 + 1),
            ({**rivals, **named, _SAME_NAME: self._text}, _support.DISTINCT_LINES + 1),
            ({**rivals, **named, **unedited}, _support.DISTINCT_LINES * 3),
            ({**named, **unedited}, 1),
            (
                {_SAME_NAME: _support.edited(self._text, 1, 2), **named, **unedited},
                _support.DISTINCT_LINES + 1,
            ),
            ({_SAME_NAME: rivals[_SAME_NAME], **unedited}, 1),
        ):
            with self.subTest(landed=tuple(landed)):
                self.assertEqual(self._added_by(self._twins, landed), added)

    def test_a_copy_of_a_kept_file_is_no_move(self) -> None:
        # The file copied stays as it is, so nothing in the diff names it, and
        # a deleted one resembles it closely enough to have been moved.
        kept = {_KEPT: _support.edited(self._text, 1)}
        for appended in ("", "extra\n"):
            with self.subTest(appended=appended):
                landed = {_SAME_NAME: kept[_KEPT] + appended, **kept}

                self.assertEqual(
                    self._added_by({_SOURCE: self._text, **kept}, landed),
                    _support.DISTINCT_LINES + len(appended.splitlines()),
                )

    def _added_by(self, before, after) -> int:
        """What a candidate adds by replacing these files with those, no other like them kept."""
        landed = (self._repo.worktree / "new").rglob("*")
        left_over = [path for path in landed if path.is_file()]
        base = self._repo.commit(before, removed=left_over)
        candidate = self._repo.commit(after, removed=before)
        return _count(self._repo, base, candidate).additions


class MeasurementCompositionTest(unittest.TestCase):
    """The measurement stops at the first end it could not establish."""

    def setUp(self) -> None:
        self._repo = _support.CandidateRepo()
        self._repo.prepare(self)

    def test_a_frozen_pair_is_counted_and_reported(self) -> None:
        base = self._repo.base()
        candidate = self._repo.commit({_FEATURE_PATH: "one\ntwo\nthree\n"})

        measured = additions._measure_candidate(
            self._repo.spec, self._repo.worktree, candidate,
        )

        self.assertTrue(measured.is_measured)
        self.assertEqual(measured.additions, 3)
        self.assertEqual(
            (measured.base_sha, measured.candidate_sha), (base, candidate),
        )

    def test_an_unproved_candidate_keeps_the_base(self) -> None:
        # What the retry needs: the base this attempt was going to measure
        # against, rather than one re-derived from a branch that has moved.
        base = self._repo.base()

        measured = additions._measure_candidate(
            self._repo.spec, self._repo.worktree, _support.ABSENT_SHA,
        )

        self.assertEqual(measured.failure, MeasurementFailure.CANDIDATE_ABSENT)
        self.assertEqual(measured.base_sha, base)
        self.assertIsNone(measured.additions)

    def test_an_unfrozen_base_stops_the_reading(self) -> None:
        candidate = self._repo.commit({_FEATURE_PATH: "one\n"})
        unreadable = FrozenCommit(failure=MeasurementFailure.BASE_UNREADABLE)
        with patch.object(
            commits, "_freeze_base_commit", return_value=unreadable,
        ), patch.object(commits, "_prove_candidate_commit") as prove:
            measured = additions._measure_candidate(
                self._repo.spec, self._repo.worktree, candidate,
            )

            prove.assert_not_called()

        self.assertEqual(measured.failure, MeasurementFailure.BASE_UNREADABLE)
        self.assertEqual(measured.base_sha, "")

    def test_the_stopping_end_hands_up_its_own_line(self) -> None:
        # The reading is taken here and reported far from here: the record
        # written for the retry, the failure both sinks carry, and the park a
        # human answers are all produced after the stderr that explains them is
        # gone. Whichever end stopped, its line rides out on the measurement.
        candidate = self._repo.commit({_FEATURE_PATH: "one\n"})
        for end, failure in _STOPPING_ENDS:
            with self.subTest(end=end):
                with patch.object(commits, end, return_value=FrozenCommit(
                    failure=failure, detail=_TRANSPORT_DETAIL,
                )):
                    measured = additions._measure_candidate(
                        self._repo.spec, self._repo.worktree, candidate,
                    )

                self.assertEqual(measured.failure, failure)
                self.assertEqual(measured.detail, _TRANSPORT_DETAIL)
