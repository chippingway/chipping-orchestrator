# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The carriers decomposition owners hand on: a run, its worktree's cleanup, a split, a child scan.

A run's plan is filled in place, so the worktree policy its disposition decides before it can raise
is the one the cleanup reads.
"""
from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import decomposition as _worktree_decomposition
from orchestrator.github import client as _client, labels as _labels, pinned_refusal as _pinned_refusal
from orchestrator.github.issues import issue_is_closed
from orchestrator.workflow.engine import record_admission as _record_admission
from orchestrator.workflow.stages.decomposition import (
    correction_records as _correction_records,
    replacement_lineage as _lineage,
    replies as _replies,
)
from orchestrator.workflow.state import WorkflowLabel


@dataclass
class _DecomposerRunPlan:
    """One decomposer run, the worktree policy it decided, the frozen read it was handed, and what it corrects.

    `replies` is the tick's frozen read as the run was handed it -- the
    replies a resume quoted, or the conversation the fresh decomposition an
    edit or a continuation buys quoted -- and None where no read was handed on:
    what the run settles where it read it, and what bounds every park
    its disposition takes, whose notice would otherwise mark read a comment
    written while the run was out.

    `correction` is the attempt a manifest correction's run answers
    (`correction_road`), None for every other run. One a later tick launches
    carries that tick's frozen read in `replies` only where the read bounds its
    parks (`DecomposerReplies.bounds`): it was handed none of those replies, so
    it settles nothing of the read. `corrected_bounded` bounds the parks of one
    launched behind its source.
    """

    agent_result: AgentResult | None
    keep_worktree: bool = False
    replies: _replies.DecomposerReplies | None = None
    correction: _correction_records.CorrectionAttempt | None = None
    corrected_bounded: bool = False

    @property
    def bounded(self) -> bool:
        """Whether every park this run's disposition takes records the thread read only through our own comments."""
        return self.replies is not None or self.corrected_bounded

    def corrected_by(self, attempt: _correction_records.CorrectionAttempt, run: AgentResult, *, bounded: bool) -> None:
        """Lay `attempt`'s correction `run` onto this plan, in place of the run it corrects, its parks `bounded`.

        The rejected run settled the read it was handed, so the correction is
        handed none of it to settle again. The plan stays the one the tick's
        cleanup honors, whichever run decides the worktree policy.
        """
        self.agent_result = run
        self.correction = attempt
        self.replies = None
        self.corrected_bounded = bounded


@dataclass
class _DecomposerCleanup:
    """One decomposer worktree's teardown, and what keeps it."""

    gh: _client.GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    run_plan: _DecomposerRunPlan

    def close(self) -> None:
        """Ask for the worktree's removal, where neither the plan nor `teardown_admitted` keeps it."""
        if self.run_plan.keep_worktree or not _record_admission.teardown_admitted(self.gh, self.issue):
            return
        _worktree_decomposition._cleanup_decompose_worktree(self.spec, self.issue.number)

    def keeps_on_refusal(self, exc_type, exc_value, traceback) -> bool:
        """Keep the worktree where the run ended on a pinned record admission refuses, and swallow nothing.

        An exit callback pushed behind `close`, so it runs first.
        """
        if exc_type is not None and issubclass(exc_type, _pinned_refusal.RecordRefused):
            self.run_plan.keep_worktree = True
        return False


@dataclass
class _SplitPlan:
    children_manifest: list
    is_umbrella: bool
    created: list[tuple[int, dict]]
    dep_graph: dict[str, list[int]]
    lineage: _lineage.ReplacementLineage = field(default_factory=_lineage.ReplacementLineage)
    attempt: str = ""
    # The manifest's rationale as `state._split_rationale_text` reads it, None
    # where it gave none, which clears what an earlier split recorded.
    rationale: str | None = None
    # Created and recorded, but held by another poller on this host when the
    # split went to seed them, or carrying a pinned record admission refuses.
    unseeded: list[int] = field(default_factory=list)
    # Each created child's drift baseline, hashed off what its create answered
    # before anything else was asked of it (`child_baseline.at_creation`), for
    # the seed under the child's claim to record, on an ordinary split and on
    # a late split's walk alike. Held in memory only: a seed left to the
    # recovery, or to a resumed late walk, is made without it.
    baselines: dict[int, str] = field(default_factory=dict)

    @classmethod
    def start(
        cls, children_manifest: list, is_umbrella: bool, lineage: _lineage.ReplacementLineage | None = None,
    ) -> _SplitPlan:
        return cls(children_manifest, is_umbrella, [], {}, lineage or _lineage.ReplacementLineage())

    def record(self, idx: int, issue_number: int, child: dict) -> None:
        self.created.append((issue_number, child))
        depends_on = list(child.get("depends_on") or [])
        if depends_on:
            self.dep_graph[str(idx)] = depends_on

    def declared_dependencies(self) -> dict[str, list[int]]:
        """The dependencies of each slice the manifest declared any for, keyed as `record` keys them.

        A slice that declared none has no entry.
        """
        return {
            str(idx): list(child["depends_on"])
            for idx, child in enumerate(self.children_manifest)
            if child.get("depends_on")
        }


@dataclass(frozen=True)
class _ChildScan:
    children: list
    issues: dict[int, Issue]
    labels: dict[int, str | None]

    def waiting(self, number: int) -> bool:
        """Whether this scan read the child open and `blocked`."""
        child = self.issues.get(number)
        if child is None or issue_is_closed(child):
            return False
        return self.labels.get(number) == WorkflowLabel.BLOCKED

    def startable(self, number: int) -> bool:
        """Whether this scan read the child `waiting`, with no `paused` or `backlog` hold on it."""
        if not self.waiting(number):
            return False
        return _labels.hard_skip_control_label(self.issues[number]) is None

    def adopt(self, current: _ChildScan | None) -> bool:
        """Take a later reading of some of these children over this one, and say whether there was one."""
        if current is None:
            return False
        self.issues.update(current.issues)
        self.labels.update(current.labels)
        return True

    def closed_unended(self, number: int, ended: Collection[str | None]) -> bool:
        """Whether this scan read the child closed on a label none of `ended` explains."""
        child = self.issues.get(number)
        if child is None or not issue_is_closed(child):
            return False
        return self.labels.get(number) not in ended
