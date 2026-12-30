# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one reading of the world says about a pending captured completion, and what an applicable one is handed as.

Five answers, because what a capture that will not go on
is OWED differs, and a caller that could not tell them apart would either
publish stale output, discard paid work on a guess, or strand the issue
behind a hold nothing ends.

APPLICABLE is the only answer that carries anything: the handoff for its road's
owner (`AdmittedCompletion`). INVALID is a reading that PROVED the capture
stale. UNCERTAIN proves nothing either way. DAMAGED is a claim nothing here may
act on or clear, never taken for an absence. WAITING is a stage the capture
waits through. What each comes to is `completion_recovery`'s.

Which reading gives which answer is `Reason`, and why is "The
captured-completion recovery" at `docs/state-machine.md#pinned-state`.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import completion_records as _records
from orchestrator.workflow.state import WorkflowLabel


class Standing(StrEnum):
    """Which of the five answers one reading gave."""

    APPLICABLE = "applicable"
    INVALID = "invalid"
    UNCERTAIN = "uncertain"
    DAMAGED = "damaged"
    WAITING = "waiting"


class Reason(StrEnum):
    """Why a reading answered as it did, in the words its log line quotes."""

    # INVALID.
    ENDED = "the issue's work has ended"
    RELABELLED = "the issue was moved off the road the capture reported on"
    HANDOFF_MOVED = "a record its handoff was frozen over has moved"
    REQUIREMENTS_MOVED = "the requirements moved since the run was handed them"
    BRANCH_MOVED = "the record names another branch"
    CHECKOUT_MOVED = "the checkout moved off the commit the report is about"
    PULL_REQUEST_ENDED = "the pull request is over"
    PULL_REQUEST_MOVED = "the pull request moved off the run's branch and heads"
    ANCHORED = "an unfinished auto rebase of its branch stands beside it"
    PREREQUISITE_GONE = "the pull request, report debt, or adjudication its road answers is gone"
    # UNCERTAIN.
    RECORD_UNREAD = "the pinned comment could not be read as the one the dispatch read"
    ISSUE_UNREAD = "the issue's labels and controls could not be read as the dispatch read them"
    MOVED_BEHIND = "the issue, its checkout, or its pull request moved behind the readings it was decided on"
    REQUIREMENTS_UNREAD = "the requirements could not be read"
    BRANCH_REFUSED = "the record names no branch live work may use"
    CHECKOUT_UNPROVEN = "the checkout the report is about is not proven the issue's own"
    PULL_REQUEST_UNREAD = "the pull request could not be read"
    PREREQUISITE_UNREAD = "a record its road answers cannot be read"
    ANCHOR_UNREAD = "an auto-rebase anchor beside it cannot be read as a commit"
    ACCOUNTING_UNRESOLVED = "its run's usage accounting has not read back"
    # DAMAGED.
    DAMAGED = "the capture or the cycle identity cannot be read"
    NOT_THIS_RECORD = "the capture belongs to another record or workflow cycle"
    # WAITING.
    WAITING = "the issue waits on a stage that does not act on a developer's work"


@dataclass(frozen=True)
class AdmittedCompletion:
    """One pending capture its road's owner is handed, with the readings that admitted it.

    `issue` is the issue as the last fetch before the handoff read
    it -- open, and asking for the requirements the run was handed; `label`
    the workflow label the dispatch resolved and that fetch read again;
    `state` the dispatcher's admitted reading, which the capture's read-back
    proved still the comment's. `pull_request_head` is the head the recorded
    pull request stood on when it was read, one `completion_sources` lets the
    capture be handed on over -- or None where the record names no pull
    request yet.
    """

    gh: GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    label: WorkflowLabel
    state: PinnedState
    capture: _records.CompletionCapture
    pull_request_head: str | None = None

    def refetched(self, issue: Issue) -> AdmittedCompletion:
        """This handoff with `issue` as the one its last fetch answered."""
        return replace(self, issue=issue)


@dataclass(frozen=True)
class Decision:
    """One reading's answer, why, and -- for an APPLICABLE one alone -- the handoff it admitted."""

    standing: Standing
    reason: Reason | None = None
    admitted: AdmittedCompletion | None = None
