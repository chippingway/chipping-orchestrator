# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Frozen inputs and decisions threaded through one auto-rebase attempt.

One record carries an attempt from the refresh that starts it through the
recovery that resumes it.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.state import WorkflowLabel


@dataclass(frozen=True)
class _PendingRewrite:
    """What one interrupted attempt recorded about the replay it made.

    The pull request and the stage are the TERMS of the attempt, recorded before
    git is allowed to touch the branch, and `sha` is the head the rebase
    produced. How a record reads as absent, in flight, or damaged is
    `attempt_records._pending_rewrite`'s to say.
    """

    sha: str = ""
    pr_number: int = 0
    stage: WorkflowLabel | None = None
    # Whether the pinned comment claims this group and cannot show it. Set by
    # the reader rather than derived here, because only the reader can see the
    # difference between a member that is absent and one carrying something it
    # could not make sense of.
    damaged: bool = False

    @property
    def is_declared(self) -> bool:
        """Whether the terms this attempt was made under read back whole."""
        if self.damaged or self.stage is None:
            return False
        return self.pr_number > 0

    @property
    def is_recorded(self) -> bool:
        """Whether all three facts came back in the shape they claim."""
        return self.is_declared and bool(self.sha)

    @property
    def carries_no_terms(self) -> bool:
        """Whether every member of the group is absent or null, which no attempt leaves beside its anchor."""
        return not (self.damaged or self.is_declared)

    @property
    def left_a_replay(self) -> bool:
        """Whether this record says the attempt got past `git rebase`.

        The terms alone do not, since they go down before git runs. A damaged record
        counts as saying so, since nothing left on it says git never ran.
        """
        return bool(self.sha) or self.damaged

    def names(self, local_head: str) -> bool:
        """Whether this record vouches for the commit a checkout stands on.

        A whole record naming another commit disowns the checkout: it says out
        loud that the checkout is not this attempt's work.
        """
        return self.is_recorded and bool(local_head) and self.sha == local_head

    def answers_for(
        self, pr_number: int, stage: WorkflowLabel | None,
    ) -> bool:
        """Whether the attempt was made for the publication being finished.

        False for a record not whole. The stage a finish moves to gets no exception,
        since the label on its own cannot say whether it was this route's
        step or somebody else's, and an issue moved to `validating` after a
        crash the push never survived looks identical.
        """
        return (
            self.is_recorded
            and self.pr_number == pr_number
            and self.stage == stage
        )


@dataclass(frozen=True)
class _AutoRebaseContext:
    """Stable inputs for one auto-rebase attempt, the refresh's own or an earlier tick's being recovered.

    `recovering` tells the two apart, and whoever builds the context has to
    state it. A finish may already have captured evidence for the head of an
    attempt being recovered, which `persistence` answers for: abandoned over a
    reset that landed, and before a park that keeps the attempt proved again over
    a checkout on disk, or abandoned with nothing proved where the checkout is
    gone. The refresh's own attempt has none.
    """

    gh: GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    state: PinnedState
    worktree: Path
    pr_number: int
    # None, or "", where the issue carries no workflow label.
    label: str | None
    # The anchor pinned as the route began, or "" where none was.
    pending_pre_rebase_sha: str
    recovering: bool
    # Read off the comment as an earlier tick's attempt is resumed, and empty until then.
    pending_rewrite: _PendingRewrite = _PendingRewrite()
    behind: int = 0
    # The trusted reply that released a park this refresh left, where one brought the attempt back.
    unparking_consumed_max: int | None = None


@dataclass(frozen=True)
class _AutoRebaseRecoverySnapshot:
    """Local and remote branch state a crash recovery goes on, "" for a head nobody read."""

    branch: str
    local_head: str
    remote_head: str = ""
    ahead: int = 0
    behind: int = 0

    @property
    def head(self) -> str:
        """The commit this checkout stands on, or "" for one that could not name its own head."""
        return self.local_head or ""


@dataclass(frozen=True)
class _AutoRebaseDecision:
    """Whether the coordinator should continue its normal rebase flow."""

    should_continue: bool
    consumed_comment_id: int | None = None


@dataclass(frozen=True)
class _ConflictRouteContext:
    """Stable inputs for routing an auto-rebase conflict to its handler."""

    gh: GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    state: PinnedState
    pr_number: int
    label: str
    behind: int
    conflicted_files: list[str]
    pr_head_sha: str | None
