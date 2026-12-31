# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The records one conflict tick hands between its owners."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    delivery_records as _delivery_records,
    prompt_context as _prompt_context,
    thread_delivery as _thread_delivery,
)
from orchestrator.workflow.engine.prompt_notes import _FOREGROUND_ONLY_NOTE


@dataclass(frozen=True)
class _ConflictContext:
    """One tick's `resolving_conflict` handles, with the one `state` its owners
    stage on, so a park and the write that must accompany it agree."""
    gh: GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    state: PinnedState


@dataclass(frozen=True)
class _WorktreeSync:
    """A PR worktree measured against its remote branch tip: the worktree
    path, the branch name, and how far HEAD is ahead / behind the freshly
    fetched `<remote>/<branch>` head."""
    worktree: Path
    branch: str
    ahead: int
    behind: int
    # The commit that ref was AT, off the same reading as the counts, which are
    # a claim about it. Empty is a tip nothing could read.
    fetched_tip: str = ""


@dataclass(frozen=True)
class _DivergeDecision:
    """Verdict of the diverged-worktree guard: whether the tick parked, plus
    the validated PR head a diverged worktree may be force-published over."""
    parked: bool
    publish_lease: str | None = None


@dataclass(frozen=True)
class _ConflictResumeRun:
    """The outputs of one locked dev resume in the rebase loop: the worktree
    the agent ran in (`_resume_dev_with_text` may re-create it), the agent
    result, and whether the resume held the tick, for an operator's pause or
    otherwise.

    `delivered` is the record of the frozen drift prompt the run was resumed on
    (`prompt_context._delivered_thread`), None on the resolution road and in a
    recovery.
    """
    worktree: Path
    dev_result: AgentResult
    paused: bool
    delivered: _delivery_records.PromptDeliverySnapshot | None = None


@dataclass(frozen=True)
class _ParkedReply:
    """What a resume takes from a reply to a parked rebase.

    `followup` is what the resolution road hands over: the replies quoted, or
    the neutral retry prompt where a bare `/orchestrator continue` retries a
    session failure. `through` is the last comment the batch holds. `retried` names the commands that retry
    consumed, empty for every other reply, and `grounding` holds the issue and the conversation a fresh spawn on
    that road is re-grounded with, those commands left out. `quoted` names the replies `followup` is built from,
    an empty one it leaves out included; a retry has none.
    """

    followup: str
    through: int
    retried: frozenset = frozenset()
    grounding: _delivery_records.IssuePromptDelivery | None = None
    quoted: frozenset = frozenset()

    @classmethod
    def quoting(
        cls, replies: list, through: int, grounding: _delivery_records.IssuePromptDelivery,
    ) -> _ParkedReply:
        """The trusted replies as the resume prompt quotes them, whole, less an empty one."""
        joined = "\n\n".join(
            _prompt_context._quote_comment_line(comment)
            for comment in replies
            if comment.body
        )
        return cls(
            f"{joined}\n\n{_FOREGROUND_ONLY_NOTE}", through,
            quoted=frozenset(comment.id for comment in replies), grounding=grounding,
        )

    def delivered_by(self, run_result: AgentResult, gh: GitHubClient, issue: Issue, state: PinnedState) -> None:
        """Record the replies the resolution road quoted as delivered, once a process was launched with them.

        How far the delivered stretch moves is `thread_delivery.DeliveredThread.carry`'s to say.
        """
        if run_result.invoked:
            delivered = _thread_delivery.DeliveredThread.read(state)
            delivered.carry(self.through, gh, issue, state, self.quoted)


@dataclass(frozen=True)
class _Replayed:
    """What the reading taken before a rebase says it is about to replace.

    The commit the branch is standing on and the fork point that commit's
    contribution is read over. Either is empty where nothing could name it,
    which `evidence._rewritten` turns into no evidence.
    """

    head: str = ""
    base_sha: str = ""


@dataclass(frozen=True)
class _RecordedReplay:
    """What the pinned comment says one replay replaced, and what it produced.

    `to_sha` is empty until a whole commit id is stamped, and any other member that will
    not read makes the whole group no record (`replay_records._read_replay`).
    """

    from_sha: str = ""
    from_base_sha: str = ""
    to_sha: str = ""
    pr_number: int = 0
