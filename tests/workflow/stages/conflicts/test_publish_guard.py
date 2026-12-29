# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from orchestrator.git import branch_transport as _branch_transport
from orchestrator.workflow.stages.conflicts import guards as _guards
from tests.support.fakes import (
    FakeGitHubClient,
    FakePR,
    FakePRRef,
    make_issue,
)
from tests.workflow.fixtures import _TEST_SPEC
from tests.workflow.git_owners import seam_patch


def _pr(sha):
    return FakePR(number=1, head_branch="b", head=FakePRRef(sha=sha))


def _state_for(issue_number: int, **state_fields):
    github = FakeGitHubClient()
    issue = make_issue(issue_number, label="workflow:resolving_conflict")
    github.add_issue(issue)
    github.seed_state(issue_number, **state_fields)
    return github.read_pinned_state(issue)


class ResolvingConflictPublishGuardUnitTest(unittest.TestCase):
    """Unit tests for the two safety probes behind the already-rebased
    force-publish decision."""

    def test_pr_head_recognizes_docs_checked_sha(self) -> None:
        # `docs_checked_sha` is the only key production code persists for
        # an orchestrator-produced PR head (set by `_handle_documenting`'s
        # success exits). PR heads from earlier in the lifecycle (the
        # initial implementing push, an intermediate fixing push) are not
        # currently recorded, so the guard refuses those by design rather
        # than guessing.
        state = _state_for(1, docs_checked_sha="abc")
        self.assertTrue(
            _guards._pr_head_orchestrator_produced(state, _pr("abc")),
        )
        self.assertFalse(
            _guards._pr_head_orchestrator_produced(state, _pr("xyz")),
        )
        # An empty/missing head never matches.
        self.assertFalse(
            _guards._pr_head_orchestrator_produced(state, _pr("")),
        )
        # No `docs_checked_sha` recorded -- e.g. a pre-docs validating
        # PR head -- must NOT match an empty-string lookup either.
        state2 = _state_for(2, dev_agent="claude")
        self.assertFalse(
            _guards._pr_head_orchestrator_produced(state2, _pr("abc")),
        )

    def test_already_rebased_reads_rev_list_count(self) -> None:
        # A count nothing could read proves no more than a base commit missing
        # from HEAD does.
        fetch_ok = MagicMock(return_value=MagicMock(returncode=0))
        for missing, rebased in ((0, True), (3, False), (None, False)):
            with (
                self.subTest(missing=missing),
                patch.object(_branch_transport, "_authed_fetch", fetch_ok),
                seam_patch("_commit_count", MagicMock(return_value=missing)),
            ):
                self.assertIs(
                    _guards._already_rebased_onto_base(_TEST_SPEC, Path("/tmp/x")), rebased,
                )

    def test_rebased_probe_fails_closed_on_fetch(self) -> None:
        # Without proving HEAD is on the CURRENT base tip, we cannot
        # let the force-publish path enable. A stale
        # `<remote>/<base>` ref would let `rev-list HEAD..<remote>/<base>`
        # report "no missing commits" purely because the local mirror is
        # behind the real base -- mis-classifying a behind-base worktree
        # as already-rebased and force-publishing it.
        fetch_fail = MagicMock(
            return_value=MagicMock(returncode=1, stdout="", stderr="boom"),
        )
        none_missing = MagicMock(return_value=0)
        with patch.object(_branch_transport, "_authed_fetch", fetch_fail), \
             seam_patch("_commit_count", none_missing):
            self.assertFalse(
                _guards._already_rebased_onto_base(_TEST_SPEC, Path("/tmp/x")),
            )
        # And the rev-list probe must be skipped entirely on fetch failure
        # -- there is no value reading a count off a stale ref.
        none_missing.assert_not_called()
