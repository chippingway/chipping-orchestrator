# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The records one fixing tick hands between its owners."""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import prompt_context as _prompt_context


@dataclass(frozen=True)
class _FixingFeedback:
    """One rescan, held per surface, with the merged readings derived.

    The four lists are what the settlement is taken from, each against the
    readers of its own surface. `issue_space` and `all_items` are views over
    them rather than members, so what one reading quotes and what it settles
    cannot part company the way two separately-built lists can.

    `thread` holds the issue text and comments from the scan that selected
    the feedback. A replay reconstructed from bookmarked ids takes its
    thread from the rescan it merges with.

    `known_through` is the newest IssueComment id the scan's two reads prove
    complete beneath (`engine/thread_delivery.known_through_both`), which the
    settlement holds the PR-side cursor to; None bounds nothing.
    """

    issue_thread: list
    pr_conversation: list
    review_comments: list
    review_summaries: list
    thread: _prompt_context.IssueRequirements | None = None
    known_through: int | None = None

    @cached_property
    def issue_thread_ids(self) -> frozenset[int]:
        """Issue replies handled by this batch, excluded from either session's history excerpt."""
        return frozenset(reply.id for reply in self.issue_thread)

    @property
    def issue_space(self) -> list:
        """Both IssueComment surfaces, in the one id order GitHub gave them."""
        return sorted(
            self.issue_thread + self.pr_conversation,
            key=lambda feedback_item: feedback_item.id,
        )

    @property
    def all_items(self) -> list:
        """Every item of the batch, in the order the dev prompt quotes them."""
        return (
            self.issue_space + self.review_comments + self.review_summaries
        )

    @property
    def requirements(self) -> _prompt_context.IssueRequirements:
        """The scan that selected this feedback and supplies the issue text for either session."""
        if self.thread is None:
            raise ValueError("A fixing resume needs the rescan that read the issue")
        return self.thread

    def merged_with(self, other: _FixingFeedback) -> _FixingFeedback:
        """Two readings of one round, joined on the surface each was read from, each item once and in id order.

        The two can overlap, since a bookmarked comment still above the
        readers is in the reconstruction and in the rescan alike, and a
        prompt that quoted it twice would ask for it to be answered twice.
        """
        return _FixingFeedback(
            issue_thread=self._joined(
                self.issue_thread, other.issue_thread,
            ),
            pr_conversation=self._joined(
                self.pr_conversation, other.pr_conversation,
            ),
            review_comments=self._joined(
                self.review_comments, other.review_comments,
            ),
            review_summaries=self._joined(
                self.review_summaries, other.review_summaries,
            ),
            thread=other.thread or self.thread,
            known_through=self._bound(other),
        )

    def _bound(self, other: _FixingFeedback) -> int | None:
        """The scan's bound of the two readings: a replay, rebuilt from pinned ids, carries none."""
        return self.known_through if other.known_through is None else other.known_through

    def _joined(self, read: list, also_read: list) -> list:
        """One surface's two readings, each item once and in id order."""
        by_id = {
            feedback_item.id: feedback_item
            for feedback_item in (*read, *also_read)
        }
        return [by_id[feedback_id] for feedback_id in sorted(by_id)]


def _no_fixing_feedback() -> _FixingFeedback:
    """The reading that found nothing, on every surface."""
    return _FixingFeedback(
        issue_thread=[],
        pr_conversation=[],
        review_comments=[],
        review_summaries=[],
    )


@dataclass(frozen=True)
class _ParkedFixingDecision:
    """Whether a parked tick is fully handled, and the batch a `/orchestrator continue` has the resume quote instead."""

    stop: bool
    replay_batch: _FixingFeedback | None = None


@dataclass(frozen=True)
class _StrandedPublication:
    """What the no-feedback bounce did with a commit stranded on the branch.

    `pushed` is a push that landed, which earns the reviewer round the fresh
    head spends. `held` is a candidate the publication seam did not hand on
    (`late_push._PushedCandidate`), or a frozen pair with no checkout to count
    it in. `unproved` is a probe that could not say where the branch stands,
    which makes "nothing to push" a guess rather than a reading, and `refusal`
    is its own clause for WHICH reading refused. With none of them set the
    branch proved in sync, no checkout is there, or the push failed.
    """

    pushed: bool = False
    held: bool = False
    unproved: bool = False
    refusal: str = ""


@dataclass(frozen=True)
class _ReportHold:
    """What one attempt to put a recorded report on its pull request did.

    `owed` is a report the issue still owes, whatever withheld it. `unread` marks
    a pull request this poll could not read, a refusal that may buy no notice
    (`report_publication._Standing`).
    """

    owed: bool = False
    unread: bool = False


@dataclass(frozen=True)
class _FixingContext:
    """The per-tick `fixing` invocation handles.

    `pr` is the pull request the tick fetched once, so the terminal check, the
    drift comparison against `pr.head.sha`, and the `conflict_round` event read one
    fetch. A reading that has to be newer takes its own (`report_publication`).
    """
    gh: GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    state: PinnedState
    pr: Any


@dataclass(frozen=True)
class _FixingResumeRun:
    """The outcome of one locked dev resume: the worktree it ran in, the agent
    result, whether the resume held the tick
    (`implementing/resume._resume_dev_with_text`), and the HEAD before/after.

    `reported` is whether the run finished on a report, taken once where this
    is built rather than by each reader parsing the message again and risking a
    different answer from one.

    `requirements_revision` is the fingerprint of the issue this session was HANDED, not recomputed after the run
    (`docs/contracts.md#c-09-reports-review-subjects-and-verification`).
    """
    worktree: Path
    dev_result: AgentResult
    paused: bool
    before_sha: str | None
    after_sha: str | None
    reported: bool = False
    requirements_revision: str = ""
