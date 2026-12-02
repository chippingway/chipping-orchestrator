# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A real issue checkout and the size-approved publication adjudication can resume."""
from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from orchestrator.git import branch_transport
from orchestrator.git.measurement import fingerprint
from orchestrator.git.worktrees import naming
from orchestrator.workflow.late_split import overrides
from orchestrator.workflow.stages.decomposition import late_coordinator
from tests.git.worktrees.real_git_test_support import _AmendedPlanRepo, _run_git
from tests.support.fakes import FakeGitHubClient
from tests.workflow.stages.decomposition.late_published_support import published_generation, seed_published_pr
from tests.workflow.stages.decomposition.late_test_support import LATE_ISSUE_NUMBER, SPLIT_BLOCKER, seed_late_issue

LABEL_DECOMPOSING = "workflow:decomposing"


class _AcceptedCheckoutCase(unittest.TestCase):
    """An authorized single verdict over a candidate past publication, from the tree at the issue's path."""

    def setUp(self) -> None:
        self.repo = _AmendedPlanRepo()
        self.branch = naming._branch_name(self.repo.spec, LATE_ISSUE_NUMBER)
        self.repo.plant(self, LATE_ISSUE_NUMBER, self.branch)
        self.gh = FakeGitHubClient()
        self.push = MagicMock(return_value=True)
        self.enterContext(patch.object(branch_transport, "_push_branch", self.push))

    def _accepted(self, *, fix_report_required: bool = False):
        """Seed the verdict a human authorized over the planted candidate, and its pull request; the issue."""
        base = _run_git("rev-parse", "main", cwd=self.repo.spec.target_root).strip()
        generation = published_generation(
            candidate_sha=self.repo.published, base_sha=base, fix_report_required=fix_report_required,
        )
        self.generation = generation
        self.pull_request = seed_published_pr(self.gh, head_branch=self.branch)
        issue = seed_late_issue(
            self.gh, generation, branch=self.branch, late_result_verdict="single",
            late_result_split_blocker=SPLIT_BLOCKER,
            late_run_cycle_id=generation.cycle_id, late_run_generation=generation.generation,
            late_source_sha=self.repo.published,
        )
        state = self.gh.read_pinned_state(issue)
        overrides.record_publication_override(state, overrides.LateOversizedPublication(
            candidate_sha=self.repo.published, base_sha=base,
            fingerprint=fingerprint._fingerprint_contribution(self.repo.worktree, base, self.repo.published).digest,
            additions=generation.additions, threshold=generation.threshold, comment_id=100,
        ))
        self.gh.write_pinned_state(issue, state)
        return issue

    def _adjudicated(self, issue):
        """Settle `issue`'s generation over its record as it stands; the outcome."""
        state = self.gh.read_pinned_state(issue)
        return late_coordinator._adjudicate_late_generation(self.gh, self.repo.spec, issue, state)
