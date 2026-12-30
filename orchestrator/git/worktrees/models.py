# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Eligibility evidence and retention reasons for one discovered candidate."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from orchestrator.git.worktrees import candidates as _candidates


class ProbeAnswer(StrEnum):
    """What one fail-closed read established about an artifact.

    `REFUTED` is an established fact about the artifact: the tree carries
    changes, the checkout is on somebody else's branch.
    `UNREADABLE` is the host saying nothing at all: git could not be run, the
    repository would not answer, the exit status was one nothing here claims
    to understand. Collapsed into `REFUTED` it would read as an artifact that
    was inspected and found wanting, and collapsed into `CONFIRMED` it would
    reclaim work on the strength of a probe that never ran.
    """

    CONFIRMED = "confirmed"
    REFUTED = "refuted"
    UNREADABLE = "unreadable"


@dataclass(frozen=True)
class BranchTip:
    """The commit one ref read resolved, or the way it did not resolve.

    `sha` carries a value under `CONFIRMED` and is empty under the other two,
    so a caller that reads it without asking `answer` first is left with a
    revision that names nothing. `REFUTED` is the ref not being there, or a
    checkout's HEAD naming no commit.
    """

    answer: ProbeAnswer
    sha: str = ""


class RetentionReason(StrEnum):
    """Why one candidate is kept rather than reclaimed.

    A read that failed stays apart from a reading nobody here can act on: the
    first can clear on its own, and an operator sent to check the API over a
    pinned comment that is no state would find nothing wrong there. That comment
    (`STATE_MALFORMED`) stays apart from an object without an admitted version
    (`STATE_UNSUPPORTED`), which can be a record another build wrote. The
    families are in `docs/observability.md#analytics-sink-analytics_log_path`
    ("terminal_artifact_cleanup records").
    """

    ISSUE_UNREADABLE = "issue_unreadable"
    STATE_UNREADABLE = "state_unreadable"
    STATE_MALFORMED = "state_malformed"
    STATE_UNSUPPORTED = "state_unsupported"
    ISSUE_OPEN = "issue_open"
    NO_WORKFLOW_LABEL = "no_workflow_label"
    AMBIGUOUS_WORKFLOW_LABEL = "ambiguous_workflow_label"
    NON_TERMINAL_LABEL = "non_terminal_label"
    OPEN_PULL_REQUEST = "open_pull_request"
    PULL_REQUEST_UNREADABLE = "pull_request_unreadable"
    CHECKOUT_UNREADABLE = "checkout_unreadable"
    FOREIGN_CHECKOUT = "foreign_checkout"
    WORKTREE_UNREADABLE = "worktree_unreadable"
    WORKTREE_DIRTY = "worktree_dirty"
    WORKTREE_IGNORED = "worktree_ignored"
    BRANCH_UNREADABLE = "branch_unreadable"
    BASE_UNREADABLE = "base_unreadable"
    REMOTE_UNREADABLE = "remote_unreadable"
    REMOTE_DIVERGENCE = "remote_divergence"
    UNACCOUNTED_COMMITS = "unaccounted_commits"


@dataclass(frozen=True)
class Retention:
    """One reason a candidate is kept, and the thing that reason is about.

    The subject is a bare name -- a branch, a checkout path, an issue, a pull
    request, the labels -- rather than a rendered sentence, so a caller is free
    to report it as it likes.
    """

    reason: RetentionReason
    subject: str


@dataclass(frozen=True)
class ProvenTip:
    """One commit a classification cleared, and the artifact holding it.

    The proof is about the commit: a teardown holding only
    the artifact's name would delete whatever that name resolves to by the
    time it gets there, which is not necessarily what anybody proved. The
    subject is a branch by name or a checkout by path, as a retention's is.
    """

    subject: str
    sha: str


@dataclass(frozen=True)
class ArtifactVerdict:
    """What one classification decided about one issue's artifacts.

    Eligibility is the absence of every reason to keep the artifacts, never
    a flag set beside them. `artifacts` is what the classification was about.
    """

    artifacts: _candidates.IssueArtifacts
    retentions: tuple[Retention, ...] = ()
    proven: tuple[ProvenTip, ...] = ()

    @property
    def eligible(self) -> bool:
        """Whether every artifact reported for this issue may be reclaimed."""
        return not self.retentions
