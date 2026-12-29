# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Squash preparation probes and message selection on the `planning` owner."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from orchestrator.git import commands
from orchestrator.git.publication import planning, titles
from orchestrator.git.verification import probes as verification_probes, status as _worktree_status
from tests.git.publication.publication_helpers import (
    GIT_HELPER,
    HARDENED_HELPER,
    WORKTREE,
    _git_result,
    _spec,
)
from tests.support.fakes import make_issue

BASE_SHA = "base1234"
ORIGINAL_HEAD = "head5678"
PLAN_ISSUE = 60
PLAN_PR = 61
PLAN_PR_REFERENCE = f" (#{PLAN_PR})"
# The reference a developer subject that copied the tracked issue's number out
# of recent history carries, which a publication takes back off.
PLAN_ISSUE_REFERENCE = f" (#{PLAN_ISSUE})"
ISSUE_TITLE = "add a sparkly thing"
PREFIXED_SUBJECT = "fix: typo"
PLAIN_SUBJECT = "add foo"
# The subject a developer commit and an earlier publication each wrote half of:
# this pull request's reference is already on it, and the tracked issue's is
# still standing ahead of that.
BOTH_REFERENCES_SUBJECT = (
    f"{PREFIXED_SUBJECT}{PLAN_ISSUE_REFERENCE}{PLAN_PR_REFERENCE}"
)
GIT_FAILURE_EXIT_CODE = 128
PREPARATION_ERROR = planning._SquashPreparationError
HEAD_HELPER = "_head_sha"
DIRTY_HELPER = "_worktree_dirty_files"
INFER_HELPER = "_infer_subject_prefix"


def _failed_git(stderr: str) -> MagicMock:
    """Serve a single failed git read carrying `stderr`."""
    return MagicMock(
        side_effect=[
            _git_result(returncode=GIT_FAILURE_EXIT_CODE, stderr=stderr),
        ],
    )


class SquashBaseShaTest(unittest.TestCase):
    """`_squash_base_sha` reads the merge base the rewrite resets onto."""

    def test_merge_base_honors_the_spec_remote(self) -> None:
        git = MagicMock(side_effect=[_git_result(stdout=f"{BASE_SHA}\n")])
        with patch.object(commands, GIT_HELPER, git):
            base_sha = planning._squash_base_sha(
                _spec(base_branch="master", remote_name="private"),
                WORKTREE,
            )
        self.assertEqual(base_sha, BASE_SHA)
        self.assertIn("private/master", git.call_args.args)

    def test_failed_merge_base_carries_the_git_detail(self) -> None:
        git = _failed_git("fatal: bad revision\n")
        with patch.object(commands, GIT_HELPER, git), self.assertRaisesRegex(PREPARATION_ERROR, "bad revision"):
            planning._squash_base_sha(_spec(), WORKTREE)

    def test_empty_merge_base_refuses_to_plan(self) -> None:
        # Unrelated histories exit 0 with no output; an empty base would
        # otherwise become the `reset --soft` target and drop the branch.
        git = MagicMock(side_effect=[_git_result(stdout="\n")])
        with patch.object(commands, GIT_HELPER, git), self.assertRaisesRegex(PREPARATION_ERROR, "empty"):
            planning._squash_base_sha(_spec(), WORKTREE)


class SquashSubjectsTest(unittest.TestCase):
    """`_squash_subjects` reads the topic commits oldest-first."""

    def test_orders_subjects_over_the_base_range(self) -> None:
        git = MagicMock(
            side_effect=[
                _git_result(stdout=f"{PREFIXED_SUBJECT}\n\n{PLAIN_SUBJECT}\n"),
            ],
        )
        with patch.object(commands, GIT_HELPER, git):
            subjects = planning._squash_subjects(WORKTREE, BASE_SHA)
        # Blank log lines are dropped so they cannot become a squash subject.
        self.assertEqual(subjects, (PREFIXED_SUBJECT, PLAIN_SUBJECT))
        self.assertIn(f"{BASE_SHA}..HEAD", git.call_args.args)

    def test_failed_log_carries_the_git_detail(self) -> None:
        git = _failed_git("fatal: bad object\n")
        with patch.object(commands, GIT_HELPER, git), self.assertRaisesRegex(PREPARATION_ERROR, "bad object"):
            planning._squash_subjects(WORKTREE, BASE_SHA)


class SquashCommitCountTest(unittest.TestCase):
    """`_squash_commit_count` answers a number or refuses to plan."""

    def test_a_count_nothing_produced_refuses(self) -> None:
        # Read as zero, either would report a branch full of approved work as
        # having nothing to squash. A failed walk carries what git said.
        for counted, detail in (
            (_git_result(returncode=GIT_FAILURE_EXIT_CODE, stderr="fatal: bad object\n"), "bad object"),
            (_git_result(stdout=""), "did not report a commit count"),
        ):
            with (
                self.subTest(detail=detail),
                patch.object(commands, HARDENED_HELPER, return_value=counted),
                self.assertRaisesRegex(PREPARATION_ERROR, detail),
            ):
                planning._squash_commit_count(WORKTREE, BASE_SHA)


class SquashMessageTest(unittest.TestCase):
    """`_squash_message` decides the rewrite and builds its commit message."""

    def test_reusable_first_subject_is_kept_verbatim(self) -> None:
        infer = MagicMock()
        with patch.object(titles, INFER_HELPER, infer):
            message = self._message(PREFIXED_SUBJECT)
        self.assertEqual(message, f"{PREFIXED_SUBJECT}\n")
        # A reusable subject needs no synthesized one, so the base-history
        # read that prefix inference costs is skipped entirely.
        infer.assert_not_called()

    def test_unprefixed_subject_uses_inferred_prefix(self) -> None:
        with patch.object(titles, INFER_HELPER, return_value="event"):
            message = self._message(PLAIN_SUBJECT)
        self.assertEqual(message, f"event: {ISSUE_TITLE}\n")

    def test_both_roads_end_in_one_reference(self) -> None:
        # Equality with the whole message is what rules out a body or trailer
        # riding along. The last three are the shapes a collapse finds a
        # reference already on: the subject an earlier approval round squashed
        # to, the tracked issue's number a developer copied out of recent
        # history, and the two standing together.
        for first_subject, subject in (
            (PREFIXED_SUBJECT, PREFIXED_SUBJECT),
            (PLAIN_SUBJECT, f"event: {ISSUE_TITLE}"),
            (f"{PREFIXED_SUBJECT}{PLAN_PR_REFERENCE}", PREFIXED_SUBJECT),
            (f"{PREFIXED_SUBJECT}{PLAN_ISSUE_REFERENCE}", PREFIXED_SUBJECT),
            (BOTH_REFERENCES_SUBJECT, PREFIXED_SUBJECT),
        ):
            with (
                self.subTest(first_subject=first_subject),
                patch.object(titles, INFER_HELPER, return_value="event"),
            ):
                self.assertEqual(
                    self._message(first_subject, PLAN_PR),
                    f"{subject}{PLAN_PR_REFERENCE}\n",
                )

    def test_a_lone_commit_is_normalized(self) -> None:
        # A branch of one is already the shape a collapse leaves, so what it
        # can still be owed is the subject -- picked by the same selection a
        # collapse uses, the synthesis a commit written with no subject at all
        # falls back to included. The last two are the branch the tracked
        # issue's number makes a rewrite of: alone it is a reference the
        # publication replaces, and standing ahead of this pull request's it
        # is the line a rewrite decided on the pull request alone would call
        # finished and leave carrying both numbers.
        for subjects, subject in (
            ((PREFIXED_SUBJECT,), PREFIXED_SUBJECT),
            ((), f"event: {ISSUE_TITLE}"),
            ((f"{PREFIXED_SUBJECT}{PLAN_ISSUE_REFERENCE}",), PREFIXED_SUBJECT),
            ((BOTH_REFERENCES_SUBJECT,), PREFIXED_SUBJECT),
        ):
            with (
                self.subTest(subjects=subjects),
                patch.object(titles, INFER_HELPER, return_value="event"),
            ):
                self.assertEqual(
                    self._planned(subjects, 1, PLAN_PR),
                    f"{subject}{PLAN_PR_REFERENCE}\n",
                )

    def test_a_branch_owed_nothing_gets_no_message(self) -> None:
        # The four shapes with no rewrite to make: a single subject already
        # ending in this pull request's reference and nothing else, a squash
        # referencing no pull request at all, the same squash over a subject
        # carrying the tracked issue -- stripping that number is part of
        # writing the reference, so an install that writes none strips none --
        # and a branch carrying no commits over its base.
        for subjects, count, pr_number in (
            ((f"{PREFIXED_SUBJECT}{PLAN_PR_REFERENCE}",), 1, PLAN_PR),
            ((PREFIXED_SUBJECT,), 1, None),
            ((f"{PREFIXED_SUBJECT}{PLAN_ISSUE_REFERENCE}",), 1, None),
            ((), 0, PLAN_PR),
        ):
            with self.subTest(subjects=subjects, pr_number=pr_number):
                self.assertEqual(
                    self._planned(subjects, count, pr_number), "",
                )

    def _message(
        self, first_subject: str, pr_number: int | None = None,
    ) -> str:
        """The message a collapse of two commits is committed under."""
        return self._planned((first_subject, PLAIN_SUBJECT), 2, pr_number)

    def _planned(
        self,
        subjects: tuple[str, ...],
        count: int,
        pr_number: int | None,
    ) -> str:
        return planning._squash_message(
            _spec(),
            WORKTREE,
            make_issue(PLAN_ISSUE, title=ISSUE_TITLE),
            planning._SquashPlan(
                BASE_SHA, ORIGINAL_HEAD, subjects=subjects, count=count,
            ),
            pr_number,
        )


class PrepareSquashTest(unittest.TestCase):
    """`_prepare_squash` collects the plan while the branch is still intact."""

    def test_multi_commit_plan_pins_head_and_message(self) -> None:
        plan = self._prepare(self._git_reading(PREFIXED_SUBJECT, PLAIN_SUBJECT))
        self.assertEqual(plan.base_sha, BASE_SHA)
        self.assertEqual(plan.original_head, ORIGINAL_HEAD)
        self.assertEqual(plan.subjects, (PREFIXED_SUBJECT, PLAIN_SUBJECT))
        self.assertEqual(plan.count, 2)
        self.assertEqual(plan.message, f"{PREFIXED_SUBJECT}{PLAN_PR_REFERENCE}\n")
        self.assertTrue(plan.rewrites)

    def test_one_commit_plans_on_its_own_subject(self) -> None:
        # Nothing is collapsed either way, so what such a branch is owed is
        # decided by the subject already on it: one the normalization would
        # write differently -- missing this pull request's reference, or
        # carrying the tracked issue's beside one an earlier publication
        # appended -- is rewritten, and one that already reads as a
        # publication writes it, which is the retry and the second approval
        # round, is left where it is, said by carrying no message.
        for subject, message in (
            (PREFIXED_SUBJECT, f"{PREFIXED_SUBJECT}{PLAN_PR_REFERENCE}\n"),
            (
                BOTH_REFERENCES_SUBJECT,
                f"{PREFIXED_SUBJECT}{PLAN_PR_REFERENCE}\n",
            ),
            (f"{PREFIXED_SUBJECT}{PLAN_PR_REFERENCE}", ""),
        ):
            with self.subTest(subject=subject):
                plan = self._prepare(self._git_reading(subject))
                self.assertEqual(plan.subjects, (subject,))
                self.assertEqual(plan.count, 1)
                self.assertEqual(plan.message, message)
                self.assertEqual(plan.rewrites, bool(message))

    def test_unreadable_head_aborts_before_log_read(self) -> None:
        self._assert_aborts_after_merge_base("original HEAD", head="")

    def test_dirty_worktree_aborts_before_log_read(self) -> None:
        # The agent left work behind; refusing here keeps the uncommitted
        # files visible instead of letting the rewrite's rollback clobber them.
        self._assert_aborts_after_merge_base(
            "uncommitted changes",
            dirty=("scratch.txt",),
        )

    def _assert_aborts_after_merge_base(
        self,
        expected_detail: str,
        **guard_overrides,
    ) -> None:
        git = self._git_reading(PREFIXED_SUBJECT, PLAIN_SUBJECT)
        with self.assertRaisesRegex(PREPARATION_ERROR, expected_detail):
            self._prepare(git, **guard_overrides)
        # Only the merge-base read happened: both guards sit ahead of the
        # count and the log alike.
        self.assertEqual(git.call_count, 1)

    def _git_reading(self, *subjects: str) -> MagicMock:
        """Serve the merge-base read, the commit count, and the log, each to the command asking for it.

        The count is walked in its own reading rather than derived from the
        log beside it, because a commit written with no message contributes no
        subject and still contributes one commit.
        """
        answers = {
            "merge-base": _git_result(stdout=f"{BASE_SHA}\n"),
            "rev-list": _git_result(stdout=f"{len(subjects)}\n"),
            "log": _git_result(stdout="".join(f"{subject}\n" for subject in subjects)),
        }
        return MagicMock(side_effect=lambda command, *_args, **_options: answers[command])

    def _prepare(
        self,
        git: MagicMock,
        *,
        head: str = ORIGINAL_HEAD,
        dirty: tuple[str, ...] = (),
    ) -> planning._SquashPlan:
        with (
            patch.object(commands, GIT_HELPER, git),
            patch.object(commands, HARDENED_HELPER, git),
            patch.object(
                verification_probes, HEAD_HELPER, return_value=head,
            ),
            patch.object(
                _worktree_status, DIRTY_HELPER, return_value=list(dirty),
            ),
        ):
            return planning._prepare_squash(
                _spec(),
                WORKTREE,
                make_issue(PLAN_ISSUE, title=ISSUE_TITLE),
                PLAN_PR,
            )
