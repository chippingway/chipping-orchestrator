# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The records one discussion tick hands between its owners."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.config import models as _config_models
from orchestrator.git.verification.status import _WorktreeStatus
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import record_admission as _record_admission
from orchestrator.workflow.stages.discussion import state as _state


@dataclass(frozen=True)
class _DiscussionRun:
    """The stable inputs one discussion-stage tick is driven by, and its road.

    Every owner stages on the one `state` read at the top, since a pinned write
    carries only the copy it is handed. `route` is settled off that same read,
    because a publication or a park overwrites the fields it is read from.
    """

    gh: GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    state: PinnedState
    route: str

    @classmethod
    def start(
        cls, gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue,
    ) -> _DiscussionRun:
        state = _record_admission.admitted_state(gh, issue)
        return cls(
            gh=gh,
            spec=spec,
            issue=issue,
            state=state,
            route=(
                _state._ROUTE_DISCUSSION_RESUME
                if _state._parked_by_discussion(state)
                else _state._ROUTE_DISCUSSION_ROUND
            ),
        )


@dataclass(frozen=True)
class _DiscussionRound:
    """What one agent round handed back, and the `HEAD` it opened on, "" where unreadable."""

    agent_result: AgentResult
    head_before: str


@dataclass(frozen=True)
class _DiscussionPrompt:
    """What one round is asked, and the replies that asking has consumed."""

    text: str
    consumed: tuple


@dataclass(frozen=True)
class _CheckoutReading:
    """What one tick found in the checkout before a round could open over it.

    `moved` stays False where `state` could not be read.
    """

    state: _WorktreeStatus
    moved: bool = False


@dataclass(frozen=True)
class _DiscussionOutcome:
    """What a finished run is routed by, with the response or the paths its park quotes.

    `park_reason` is None for a run that gets no disposition.
    """

    park_reason: str | None
    response: str = ""
    dirty_files: tuple[str, ...] = ()


@dataclass(frozen=True)
class _PlanArtifact:
    """What the branch is carrying, judged against what may be published.

    Every field is filled at the one site that probes for it -- none of them
    defaults -- because each probe answers for a way the publication can be wrong,
    and a default would be this stage deciding one of them without asking. The
    checkout and the branch ride with the probes run against them, so a push is
    made from the tree that was inspected.
    """

    branch: str
    worktree: Path
    plan_path: str
    head_sha: str
    head_attached: bool
    base_sha: str
    tree_readable: bool
    plan_in_head: bool
    dirty_files: tuple[str, ...]
    changed_paths: tuple[str, ...]

    @property
    def publishable(self) -> bool:
        """True when every probe vouches for publishing the plan.

        The tree has to be clean because uncommitted work beside the plan is work
        the PR would not show. What the other conditions rule out is in
        `docs/state-machine.md#_handle_discussion-label-discussion`
        ("`_handle_discussion`").
        """
        return all((
            self.head_sha,
            self.head_attached,
            self.base_sha,
            self.tree_readable,
            self.plan_in_head,
            not self.dirty_files,
            self.changed_paths == (self.plan_path,),
        ))
