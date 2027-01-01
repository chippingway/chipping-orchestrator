# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The records one in_review tick hands between its owners."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import delivery_records as _delivery_records, thread_delivery as _thread_delivery


@dataclass(frozen=True)
class _InReviewContext:
    """The per-tick `in_review` handles.

    `pr` is the live PR fetched as the tick opens, so the mergeability answer and
    the head SHA a ping is keyed on are read off one object. `pr_number` is the
    pinned number, already proven present.
    """
    gh: GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    state: PinnedState
    pr: Any
    pr_number: Any


@dataclass(frozen=True)
class _AnsweredIssueSpace:
    """What a watermark walk may advance through without owing anybody.

    `ours` is the orchestrator id ledger, `consumed` the stretch of the issue
    thread developer prompts have been handed (`thread_delivery`, which says
    nothing about the pull request's conversation), `delivered` the ids a
    prompt's record leaves no reader owed, and `known_through` the newest id
    the walk's two reads prove complete beneath -- None until `read_through`
    says, which crosses nothing.
    """
    ours: set
    consumed: _thread_delivery.DeliveredThread
    delivered: set
    known_through: int | None = None

    def read_through(self, above: list, floor: int | None) -> _AnsweredIssueSpace:
        """These answers, bounded by the two reads `above` was taken in.

        `above` is `surfaces._issue_space_above`'s tagged merge, whose issue
        thread is the read taken first, and `floor` the mark it was taken above.
        How those bound a walk is `thread_delivery.known_through`'s to say.
        """
        first_read = [seen for seen, on_the_thread in above if on_the_thread]
        return replace(self, known_through=_thread_delivery.known_through(
            first_read, floor, *self.consumed.recorded(), *self.ours, *self.delivered,
        ))


@dataclass(frozen=True)
class _DriftResume:
    """Outcome of the drift dev-resume: the (possibly recreated) worktree, the
    agent result, whether the resume answered a hold (`paused`), the pre-resume
    HEAD used to tell a pushed fix from a no-commit ack, and what its prompt
    delivered.

    `delivery` is the record settled where the run counts as having read it: the
    one frozen WITH the prompt on a live tick, and on a recovery the captured
    reading reduced to its requirements revision, which names no comment.

    `carried` is what the shared IssueComment cursor's carry is handed instead
    on a recovery (`captured_drift._carried`).
    """
    worktree: Any
    dev_result: Any
    paused: bool
    before_sha: Any
    delivery: _delivery_records.PromptDeliverySnapshot
    carried: _delivery_records.PromptDeliverySnapshot | None = None

    @property
    def requirements_revision(self) -> str:
        """The baseline this run's report is stamped with: the delivery's, not the drift check's.

        It counts the whole reading the prompt's excerpt was cut from, what that excerpt leaves out included.
        """
        return self.delivery.requirements_revision or ""
