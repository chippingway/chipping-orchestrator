# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The record a report refresh freezes for the helper that reads its run.

`_ReportRefresh` carries what the refresh proved before the developer was
asked. `debt` is the claim the refresh answers, and its
`rewritten_head` is the commit the pull request, the code-publication receipt,
and a clean checkout were each proved to stand on before the run -- the head the
report is asked about and recorded for. `requirements` is the baseline the
drift check had just proved current, which the report is stamped with
(`docs/contracts.md#c-09-reports-review-subjects-and-verification`). `approved`
is the commit the settled report is about where that is neither head the debt
names -- the approved commit this orchestrator's approval squash collapsed, or
its final docs pass documented, into the head the rewrite replaced, proved so
before the run -- and "" otherwise, so the developer is told which commit the
report standing there describes; `documented` says it was the docs pass. The recovery of
a captured refresh asks no developer and names neither (`captured_refresh`).
"""
from __future__ import annotations

from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import drift as _drift
from orchestrator.workflow.engine.report_rewrite_debt import RewriteDebt
from orchestrator.workflow.stages.validating import report_settlement as _settlement


@dataclass(frozen=True)
class _ReportRefresh:
    """One refresh of the report a rewritten head is owed, frozen before its run."""

    gh: GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    state: PinnedState
    debt: RewriteDebt
    requirements: str
    approved: str = ""
    documented: bool = False

    @property
    def head(self) -> str:
        """The commit this orchestrator rewrote the pull request onto."""
        return self.debt.rewritten_head

    def requirements_moved(self, issue: Issue) -> bool:
        """Whether `issue`'s requirements have moved past the baseline on `state`."""
        return _drift._detect_user_content_change(self.gh, issue, self.state) is not None

    def parks(self, detail: str) -> None:
        """Park the report this refresh cannot deliver, once, for a human (`report_undeliverable`)."""
        _settlement._parks(self.gh, self.issue, self.state, detail)

    def write(self) -> None:
        """Write what the refresh staged onto the pinned comment."""
        self.gh.write_pinned_state(self.issue, self.state)
