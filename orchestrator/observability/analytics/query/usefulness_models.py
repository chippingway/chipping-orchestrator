# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a review usefulness read answers with: the linked rows, the scores and coverage, and the runs behind them.

`RubricScores` is one rubric version's score distribution beside the
denominators it has to be read against: the findings delivered to the
responses whose delivered count is known, how many of those no synced valid
score names, how many responses state no delivered count at all, how many
explanations were cut, and how many responses arrived incomplete. A response
whose records state no rubric -- one that scored nothing -- is grouped under
None, so its unscored findings are counted without being filed under a rubric
nobody recorded.

`CollectionGaps` counts what the records could not link: reviews no batch
arrived for, reviews holding fewer findings than their counting batch declared
and did not omit or whose every batch records a failed step, incomplete
responses, responses naming no review, batches naming no review reference,
records of the current version lacking a field a link needs, and records of
another observation version, which are counted and never read.

`AgentRun` is one invocation the records name, beside its run record where
one is joined by invocation identity: its costs, token total, input and
output token counts, duration, and exit status are read off that record
alone. `RunTotals` folds runs counting
each invocation once, however many findings, responses, or roles it has.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from orchestrator.observability.analytics.invocation_identity import RecordedInvocation
from orchestrator.observability.analytics.query.cost_cohorts import EMPTY_COST_COHORT, CostCohort, fold_cohorts
from orchestrator.observability.analytics.query.review_models import (
    ObservationDiagnostic,
    ReviewOccurrence,
    ReviewResponse,
    TaskSnapshot,
)


@dataclass(frozen=True)
class RubricScores:
    """One rubric version's scores, keyed by score, with the coverage they were collected at.

    `delivered` and `unscored` count only the responses whose delivered count
    is known; `unknown_delivered` counts the rest, whose scores are in
    `scores` all the same. `unscored` is the delivered findings no synced
    valid score names: one the reply left unscored, scored invalidly, or
    scored in a record a partial write lost before the sync each counts, so
    it is a collection count, not a judgment that the finding went unread.
    """

    rubric_version: int | None
    scores: Mapping[int, int]
    responses: int
    delivered: int
    unscored: int
    unknown_delivered: int
    truncated: int
    incomplete: int

    @property
    def scored(self) -> int:
        """Every score the group holds."""
        return sum(self.scores.values())


@dataclass(frozen=True)
class CollectionGaps:
    """What the selected records could not link, each counted once."""

    orphan_reviews: int = 0
    incomplete_reviews: int = 0
    incomplete_responses: int = 0
    unlinked_responses: int = 0
    unreferenced_batches: int = 0
    unreadable: int = 0
    unsupported: int = 0


@dataclass(frozen=True)
class AgentRun:
    """One invocation the records name, and what its own run record states; nothing where none was joined."""

    invocation: RecordedInvocation
    recorded: bool
    agent_role: str | None = None
    duration_s: float | None = None
    exit_code: int | None = None
    timed_out: bool | None = None
    total_tokens: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost: CostCohort = EMPTY_COST_COHORT


@dataclass(frozen=True)
class RunTotals:
    """Runs folded once per invocation: their cost, known tokens, duration, and how many failed or timed out.

    `invocations` counts every distinct invocation folded and `recorded` the
    ones a run record was joined for; the rest state nothing and add nothing.
    """

    invocations: int = 0
    cost: CostCohort = EMPTY_COST_COHORT
    total_tokens: int = 0
    unknown_token_runs: int = 0
    duration_s: float = 0
    failed_runs: int = 0
    timed_out_runs: int = 0

    @property
    def recorded(self) -> int:
        return self.cost.runs

    @classmethod
    def of(cls, runs: Iterable[AgentRun]) -> RunTotals:
        """Fold `runs`, the first of each invocation alone, so a run listed twice is still counted once."""
        distinct: dict[RecordedInvocation, AgentRun] = {}
        for listed in runs:
            distinct.setdefault(listed.invocation, listed)
        recorded = [run for run in distinct.values() if run.recorded]
        return cls(
            invocations=len(distinct),
            cost=fold_cohorts(run.cost for run in recorded),
            total_tokens=sum(run.total_tokens or 0 for run in recorded),
            unknown_token_runs=sum(run.total_tokens is None for run in recorded),
            duration_s=sum(run.duration_s or 0 for run in recorded),
            failed_runs=sum(bool(run.exit_code) for run in recorded),
            timed_out_runs=sum(run.timed_out is True for run in recorded),
        )


@dataclass(frozen=True)
class ReviewUsefulness:
    """The linked records of a selection, the scores by rubric version, the gaps, and the runs they name.

    `responses` lists every response, those naming no review included, and
    `diagnostics` every diagnostic, a task snapshot's and each a review batch
    carries included. `runs` holds
    each named invocation once, in the order the records first named it, and
    `run_totals` is their fold.
    """

    reviews: tuple[ReviewOccurrence, ...] = ()
    responses: tuple[ReviewResponse, ...] = ()
    snapshots: tuple[TaskSnapshot, ...] = ()
    diagnostics: tuple[ObservationDiagnostic, ...] = ()
    rubrics: tuple[RubricScores, ...] = ()
    gaps: CollectionGaps = field(default_factory=CollectionGaps)
    runs: tuple[AgentRun, ...] = ()
    run_totals: RunTotals = field(default_factory=RunTotals)
