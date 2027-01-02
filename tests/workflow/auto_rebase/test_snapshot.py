# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a recovery decides on the heads read for it, its fail-closed exits, and the two clears.

What each git command behind those heads is asked, and how its answer reads, is
`tests/git/base_sync/test_fetched_branch.py`'s.
"""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from orchestrator.git.publication import probes as publication_probes
from orchestrator.workflow.auto_rebase import snapshot
from tests.git.base_sync.sync_test_support import _diverged, _git_result, _patch_base_sync
from tests.workflow.auto_rebase import base_sync_helpers as fixtures
from tests.workflow.auto_rebase.park_assertions import _assert_untouched, _rolled_back_notice

DIVERGENCE = "_branch_divergence"

LOCAL_HEAD = ("rev-parse", "--verify", "HEAD")

REMOTE_REF = f"refs/remotes/origin/{fixtures.BRANCH}"

FETCH_ERROR = "fatal: could not read Username for 'https://github.com'"

RESOLVE_ERROR = "fatal: bad revision"

# A `rev-parse` git refused, and one that landed naming no commit.
UNRESOLVED = _git_result(returncode=fixtures.GIT_FAILURE_EXIT_CODE, stderr=RESOLVE_ERROR)

NAMED_NONE = _git_result(stdout="\n")


# The anchor an out-of-band edit repoints the attempt to.
MOVED_ANCHOR = "0dd0a5c4" * 5

# The two clears, beside whether a landed one lets the tick's rebase go on.
CLEARS = (
    ("an ineligible label", snapshot._clear_ineligible_recovery, False),
    ("an unmoved head", snapshot._clear_unchanged_recovery, True),
)

# How a clear's write can fail to land, beside the anchor the comment then
# carries: refused before anything landed and landed with its answer lost, as
# the client names each, and over an anchor the comment came to spell otherwise
# without the recovery, which is kept as it stands.
UNLANDED = (
    ("refused", "refused", fixtures.PRE_REBASE_SHA),
    ("landed, its answer lost", "lost", None),
    ("the attempt moved", MOVED_ANCHOR, MOVED_ANCHOR),
)


def _anchored_context():
    """A recovery context over an attempt that pinned its anchor and nothing else."""
    return fixtures._recovery_context(
        pending_auto_base_rebase_push_sha=fixtures.PRE_REBASE_SHA,
    )


def _breaks(context, how: str) -> None:
    """Fail `context`'s next pinned-comment edit as the client names `how`, or repoint the comment's anchor to it.

    The anchor is repointed after the tick read the comment, by no write of
    the recovery's.
    """
    if how in {"refused", "lost"}:
        getattr(context.gh.pinned_failures, how).add(fixtures.ISSUE)
        return
    moved = context.gh.read_pinned_state(context.issue)
    moved.set(fixtures.KEY_PENDING_PUSH_SHA, how)
    context.gh.write_pinned_state(context.issue, moved)


class ClearRecoveryAnchorTest(unittest.TestCase):
    """Both no-op exits drop the anchor in a write of their own, and only a landed one lets the rebase go on."""

    def test_a_landed_clear_drops_the_anchor(self) -> None:
        # An operator relabelled away from the refresh-driven stages, so no
        # rebase runs this tick; HEAD never left the anchor, so the caller
        # continues into the normal rebase flow on the same tick -- with the
        # tick's state reading as the comment the clear landed on.
        for exit_, clear, goes_on in CLEARS:
            with self.subTest(exit=exit_):
                context = self._context()

                self.assertIs(clear(context), not goes_on)

                published = context.gh.pinned_data(fixtures.ISSUE)
                self.assertIsNone(published.get(fixtures.KEY_PENDING_PUSH_SHA))
                self.assertEqual(json.loads(context.state.synced), published)
                self.assertEqual(context.gh.write_state_calls, 1)

    def test_an_unlanded_clear_holds_the_tick(self) -> None:
        # A clear that was refused, whose answer was lost, or that met an
        # attempt moved without the recovery owns the tick, so no rebase
        # pins and pushes behind it. The tick's state keeps the attempt and
        # is withheld from any whole-state write; the comment keeps whatever
        # it carries, for the next tick to read.
        for exit_, clear, _goes_on in CLEARS:
            with self.subTest(exit=exit_):
                self._holds(clear)

    def _holds(self, clear) -> None:
        """Ask `clear` over each way its write fails to land, and read back what it held."""
        for unlanded, breaks, anchored in UNLANDED:
            with self.subTest(unlanded=unlanded):
                context = self._context(breaks)

                with self.assertLogs("orchestrator.base_sync", "WARNING"):
                    self.assertTrue(clear(context))

                standing = context.gh.pinned_data(fixtures.ISSUE).get(fixtures.KEY_PENDING_PUSH_SHA)
                self.assertEqual(standing, anchored)
                self.assertEqual(context.state.get(fixtures.KEY_PENDING_PUSH_SHA), fixtures.PRE_REBASE_SHA)
                self.assertTrue(context.state.withheld)

    def _context(self, breaks: str | None = None):
        """An anchored attempt's recovery context, `breaks` done to it."""
        context = _anchored_context()
        if breaks is not None:
            _breaks(context, breaks)
        return context


def _ran(step, answers: dict, **git) -> SimpleNamespace:
    """`step` run on an anchored attempt: its answer, beside the context it ran over and the git under it.

    Git answers each command in `answers` as stated, and lands every other one.
    """
    context = _anchored_context()
    hardened = MagicMock(side_effect=lambda *command, **_options: answers.get(command, _git_result()))
    with _patch_base_sync(hardened=hardened, **git):
        return SimpleNamespace(answer=step(context), context=context, hardened=hardened)


class FetchRecoverySnapshotTest(unittest.TestCase):
    """A snapshot opens only behind a fetch that landed, whatever the checkout then reads."""

    def test_a_landed_fetch_opens_the_snapshot(self) -> None:
        # A local head git would not name, whether its read failed or came
        # back empty, is carried as none for the comparison to answer, with
        # nothing parked here.
        for read, local_head in (
            (_git_result(stdout=f"{fixtures.RECOVERED_SHA}\n"), fixtures.RECOVERED_SHA),
            (UNRESOLVED, ""),
            (NAMED_NONE, ""),
        ):
            with self.subTest(read=read):
                opened = self._opens(_git_result(), read)

                self.assertEqual(opened.answer, fixtures._snapshot(local_head=local_head, remote_head=""))
                _assert_untouched(self, opened.context.gh)

    def test_failed_fetch_parks_with_the_git_error(self) -> None:
        # Without the fetch there is no remote head to compare against, so
        # the recovery aborts rather than trusting a stale tracking ref.
        refused = self._opens(
            _git_result(returncode=fixtures.GIT_FAILURE_EXIT_CODE, stderr=FETCH_ERROR), _git_result(),
        )

        self.assertIsNone(refused.answer)
        notice = _rolled_back_notice(self, refused.context, refused.hardened)
        self.assertIn(f"the fetch of `origin/{fixtures.BRANCH}`", notice)
        self.assertIn(FETCH_ERROR, notice)

    def _opens(self, fetched, read) -> SimpleNamespace:
        """The snapshot opened where the branch fetch answers `fetched` and the checkout's head `read`."""
        return _ran(
            snapshot._fetch_recovery_snapshot, {LOCAL_HEAD: read}, fetch=MagicMock(return_value=fetched),
        )


class ReadRemoteRecoveryHeadTest(unittest.TestCase):
    """A remote head that cannot be read is never guessed at."""

    def test_read_returns_the_fetched_sha(self) -> None:
        read = self._reads(_git_result(stdout=f"{fixtures.REMOTE_SHA}\n"))

        self.assertEqual(read.answer, fixtures.REMOTE_SHA)
        _assert_untouched(self, read.context.gh)

    def test_unreadable_head_aborts(self) -> None:
        # Both abort, and the notice says which of the two it was: a resolve
        # git refused carries its error, and one that named nothing says so.
        for answered, told in ((UNRESOLVED, RESOLVE_ERROR), (NAMED_NONE, "returned no SHA")):
            with self.subTest(told=told):
                refused = self._reads(answered)

                self.assertIsNone(refused.answer)
                notice = _rolled_back_notice(self, refused.context, refused.hardened)
                self.assertIn(REMOTE_REF, notice)
                self.assertIn(told, notice)

    def _reads(self, answered) -> SimpleNamespace:
        """The remote head taken where the tracking ref resolves as `answered`."""
        return _ran(
            lambda context: snapshot._read_remote_recovery_head(context, fixtures.BRANCH),
            {("rev-parse", REMOTE_REF): answered},
        )


class CompleteRecoverySnapshotTest(unittest.TestCase):
    """Divergence counts are only read once the heads are known to differ."""

    def test_matching_heads_skip_the_divergence_probe(self) -> None:
        ahead_behind = MagicMock()

        completed = self._complete(
            fixtures.RECOVERED_SHA, ahead_behind=ahead_behind,
        )

        # Equal heads already answer the question the counts would, and the
        # probe costs two more git invocations against the worktree.
        ahead_behind.assert_not_called()
        self.assertEqual(completed.remote_head, fixtures.RECOVERED_SHA)
        self.assertEqual((completed.ahead, completed.behind), (0, 0))

    def test_differing_heads_carry_the_counts(self) -> None:
        completed = self._complete(
            fixtures.REMOTE_SHA,
            ahead_behind=MagicMock(return_value=_diverged(1, 2)),
        )

        self.assertEqual(completed.remote_head, fixtures.REMOTE_SHA)
        self.assertEqual((completed.ahead, completed.behind), (1, 2))
        self.assertEqual(completed.branch, fixtures.BRANCH)

    def test_unreadable_remote_completes_nothing(self) -> None:
        with patch.object(
            snapshot,
            "_read_remote_recovery_head",
            MagicMock(return_value=None),
        ):
            completed = snapshot._complete_recovery_snapshot(
                fixtures._recovery_context(),
                fixtures._snapshot(remote_head=""),
            )

        self.assertIsNone(completed)

    def _complete(self, remote_head: str, *, ahead_behind: MagicMock):
        with patch.object(
            snapshot,
            "_read_remote_recovery_head",
            MagicMock(return_value=remote_head),
        ), patch.object(
            publication_probes, DIVERGENCE, ahead_behind,
        ):
            return snapshot._complete_recovery_snapshot(
                fixtures._recovery_context(),
                fixtures._snapshot(
                    local_head=fixtures.RECOVERED_SHA, remote_head="",
                ),
            )
