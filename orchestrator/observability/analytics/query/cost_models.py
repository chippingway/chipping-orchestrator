# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The rows one window's spend is broken down into.

Each row here answers "where did the money go" along one axis -- review round,
backend, repo, or the pricing source the parser could attach, and for the runs
it could not price, the model and the reason. Why a group's cost is a cohort
and not one amount is `cost_cohorts`' to say, why its bands are an allocation
`cache_shares`', and why unknown token totals are counted apart `token_totals`'.
"""

from __future__ import annotations

from dataclasses import dataclass

from orchestrator.observability.analytics.query.cache_shares import NO_TOKEN_SHARE, TokenShareBands
from orchestrator.observability.analytics.query.cost_cohorts import EMPTY_COST_COHORT, CostCohort, fold_cohorts


@dataclass(frozen=True)
class ReviewRoundBucketRow:
    """Per-review-round development and review cost of agent runs.

    `bucket` is the categorical round string `review_rounds` groups the runs under.

    `developer_cost` and `reviewer_cost` are the cohorts the round's
    implementation / fix runs and its automated review runs fold to,
    each counting its own runs, and the bands split each role's own
    stated amount.
    """

    bucket: str
    runs: int
    failed: int = 0
    developer_cost: CostCohort = EMPTY_COST_COHORT
    reviewer_cost: CostCohort = EMPTY_COST_COHORT
    developer_bands: TokenShareBands = NO_TOKEN_SHARE
    reviewer_bands: TokenShareBands = NO_TOKEN_SHARE

    @property
    def developer_runs(self) -> int:
        return self.developer_cost.runs

    @property
    def reviewer_runs(self) -> int:
        return self.reviewer_cost.runs

    @property
    def cost(self) -> CostCohort:
        """The round's two roles folded into one cohort."""
        return fold_cohorts((self.developer_cost, self.reviewer_cost))


@dataclass(frozen=True)
class BackendEfficiencyRow:
    """Per-`backend` aggregate of agent runs.

    `avg_duration_s` is None when none of the backend's
    runs carried a duration. `cache_tokens` and `output_tokens` are the cache
    and output counters inside the known `total_tokens`.
    """

    backend: str
    runs: int
    failed: int = 0
    avg_duration_s: float | None = None
    cost: CostCohort = EMPTY_COST_COHORT
    total_tokens: int = 0
    unknown_token_runs: int = 0
    cache_tokens: int = 0
    output_tokens: int = 0

    @property
    def input_side_tokens(self) -> int:
        """The known totals less their output: the uncached input and the cache tokens, each counted once."""
        return max(self.total_tokens - self.output_tokens, 0)


@dataclass(frozen=True)
class RepoBreakdownRow:
    """Per-`repo` rollup over the filter window: its distinct issue numbers, its events, its finished runs, and their
    cost."""

    repo: str
    issues: int
    events: int
    agent_exits: int = 0
    cost: CostCohort = EMPTY_COST_COHORT


@dataclass(frozen=True)
class CostCoverageRow:
    """Per-`cost_source` count and token rollup of agent runs.

    Rows whose `cost_source` is NULL surface under `"unknown"`, distinct
    from the `unknown-price` string the parser writes.
    """

    cost_source: str
    runs: int
    total_tokens: int = 0
    unknown_token_runs: int = 0


@dataclass(frozen=True)
class UnpricedReasonRow:
    """How many of a selection's unpriced runs one model was left unpriced on for one reason.

    `reason` is one the usage estimators record (`usage.unpriced`), or `None` for the runs whose record states no
    reason, grouped as the `unpriced_reasons` module says. A run giving several reasons, or
    giving one on several models, is counted once under each pair, so the
    rows can overlap and their sum exceed the selection's unpriced runs.
    """

    model: str
    reason: str | None
    runs: int
