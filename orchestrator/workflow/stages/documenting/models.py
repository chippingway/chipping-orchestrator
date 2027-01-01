# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The frozen records one documenting tick hands between its owners.

`_DocumentingContext`'s `branch` and `pr_number` are tick-invariant once the
missing-`pr_number` guard has passed, so a consumer reads them off the context
rather than re-deriving a branch name the pinned state may already override.

`_DocumentingRun` carries what the disposition cannot re-derive after the fact:
`before_sha` is the only thing that tells a commit this run produced from one
already on the branch, `recovered` distinguishes the shortcut that spawned no
agent, and `ahead` counts the commits found ahead of the remote before the run.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState


@dataclass(frozen=True)
class _DocumentingContext:
    gh: GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    state: PinnedState
    branch: str
    pr_number: Any


@dataclass(frozen=True)
class _DocumentingRun:
    worktree: Any
    agent_result: AgentResult
    before_sha: str
    recovered: bool
    paused: bool
    ahead: int
    # The head `<remote>/<branch>` was at when `ahead` was counted, from the
    # same fetch.
    publication_head: str = ""

    @property
    def entered_head(self) -> str:
        """The head the push this run earns would replace.

        The remote tip this tick fetched, because that is what a force-push
        replaces, whatever head the run started on. `before_sha` stands in only
        for a run built with no tip.
        """
        return self.publication_head or self.before_sha
