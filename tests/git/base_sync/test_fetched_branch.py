# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The branch fetch, and the checkout and remote heads read behind it."""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from orchestrator.config import models as _config_models
from orchestrator.git import branch_transport, commands
from orchestrator.git.base_sync import fetched_branch as _fetched_branch
from tests.git.base_sync.sync_test_support import _git_result

_WORKTREE = Path("/tmp/fetched-branch-wt")

_BRANCH = "orchestrator/acme__widget/issue-7"

_REMOTE_REF = f"refs/remotes/upstream/{_BRANCH}"

_HEAD = "be40e5ba" * 5

_GIT_ERROR = "fatal: could not read from remote repository"

_SPEC = _config_models.RepoSpec(
    slug="acme/widget",
    target_root=Path("/tmp/fetched-branch-target"),
    base_branch="main",
    remote_name="upstream",
)

_FAILED = _git_result(returncode=1, stderr=f"{_GIT_ERROR}\n")

_FAILED_SILENTLY = _git_result(returncode=1, stderr=None)

# What either head reads for each answer of the `rev-parse` behind it: a commit,
# none named, and a command that failed.
_HEADS = (
    (_git_result(stdout=f"{_HEAD}\n"), _fetched_branch._HeadReading(sha=_HEAD)),
    (_git_result(stdout="\n"), _fetched_branch._HeadReading(sha="")),
    (_FAILED, _fetched_branch._HeadReading(sha=None, error=_GIT_ERROR)),
    (_FAILED_SILENTLY, _fetched_branch._HeadReading(sha=None)),
)


class CheckoutHeadPastTheFetchTest(unittest.TestCase):
    """The fetch updates the tracking ref, and only behind one that landed is the checkout's head read."""

    def test_the_head_is_read_behind_the_fetch(self) -> None:
        # A checkout git could not resolve the head of is no checkout naming none.
        for answered, expected in _HEADS:
            with self.subTest(expected=expected):
                fetch = MagicMock(return_value=_git_result())
                hardened = MagicMock(return_value=answered)

                read = self._reads(fetch, hardened)

                # The explicit refspec is what makes a single-branch clone
                # update `refs/remotes/...`, the ref the remote head is read
                # off, instead of leaving the payload in FETCH_HEAD.
                fetch.assert_called_once_with(
                    _SPEC, f"+refs/heads/{_BRANCH}:{_REMOTE_REF}", cwd=_WORKTREE,
                )
                hardened.assert_called_once_with("rev-parse", "--verify", "HEAD", cwd=_WORKTREE)
                self.assertEqual(read, expected)

    def test_a_failed_fetch_reads_no_head(self) -> None:
        for failed, error in ((_FAILED, _GIT_ERROR), (_FAILED_SILENTLY, "")):
            with self.subTest(error=error):
                hardened = MagicMock()

                read = self._reads(MagicMock(return_value=failed), hardened)

                hardened.assert_not_called()
                self.assertEqual(read, _fetched_branch._HeadReading(sha=None, error=error, fetched=False))

    def _reads(self, fetch: MagicMock, hardened: MagicMock) -> _fetched_branch._HeadReading:
        with patch.object(branch_transport, "_authed_fetch", fetch), patch.object(
            commands, "_git_hardened", hardened,
        ):
            return _fetched_branch._checkout_head_past_the_fetch(_SPEC, _WORKTREE, _BRANCH)


class FetchedRemoteHeadTest(unittest.TestCase):
    """The remote's head is the tracking ref's, and a ref git could not resolve is no empty answer."""

    def test_each_answer_is_told_apart(self) -> None:
        for answered, expected in _HEADS:
            with self.subTest(expected=expected):
                hardened = MagicMock(return_value=answered)

                with patch.object(commands, "_git_hardened", hardened):
                    read = _fetched_branch._fetched_remote_head(_SPEC, _WORKTREE, _BRANCH)

                hardened.assert_called_once_with("rev-parse", _REMOTE_REF, cwd=_WORKTREE)
                self.assertEqual(read, expected)
