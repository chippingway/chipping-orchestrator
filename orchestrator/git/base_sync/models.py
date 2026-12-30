# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Frozen inputs and decisions threaded through one auto-rebase attempt.

The contexts are kept in one owner, so the fields a resumed attempt carries
stay beside the ones the interrupted one was made from.
"""
from __future__ import annotations

from collections.abc import Callable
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
    """Stable inputs for one refresh-time PR rebase attempt."""

    gh: GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    state: PinnedState
    worktree: Path
    pr_number: int
    behind: int
    label: WorkflowLabel | None
    pending_pre_rebase_sha: str | None


@dataclass(frozen=True)
class _AutoRebaseRequest:
    """What the refresh read for one PR-having worktree, before the attempt's derived fields."""

    gh: GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    state: PinnedState
    worktree: Path
    pr_number: int
    behind: int

    def to_context(self, pending_field: str) -> _AutoRebaseContext:
        """Read the workflow label and the recovery anchor as the route begins."""
        return _AutoRebaseContext(
            gh=self.gh,
            spec=self.spec,
            issue=self.issue,
            state=self.state,
            worktree=self.worktree,
            pr_number=self.pr_number,
            behind=self.behind,
            label=self.gh.workflow_label(self.issue),
            pending_pre_rebase_sha=self.state.get(pending_field),
        )


@dataclass(frozen=True)
class _AutoRebaseRecoveryContext:
    """Stable inputs for finalizing one interrupted auto-rebase."""

    gh: GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    state: PinnedState
    worktree: Path
    pr_number: int
    label: str
    pending_pre_rebase_sha: str
    pending_rewrite: _PendingRewrite = _PendingRewrite()
    behind: int = 0
    unparking_consumed_max: int | None = None
    # What the workflow's recovery owes over a reset that takes the checkout
    # off the head the attempt landed, staged on `state` before the attempt is
    # dropped from it (`persistence._releases_over_the_reset`). None owes nothing.
    settles_over_a_reset: Callable[[], None] | None = None
    # What the workflow's recovery asks of this context before a park that
    # keeps the attempt standing for a human's reply: whether the park may go
    # on (`persistence._proves_before_the_park`). None asks nothing.
    proves_before_a_park: Callable[[_AutoRebaseRecoveryContext], bool] | None = None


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
