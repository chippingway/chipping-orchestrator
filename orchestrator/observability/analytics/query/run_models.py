# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one run, one issue, or one traced event is reported as.

The trace row carries the `result` name the page reads an event outcome by, which is
the column and the record field it was recorded under: the field is stored
under `event_result` because a bare `result` is a name the style guide rejects,
and the public name is installed as a property so the two can never hold
different values.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from orchestrator.observability.analytics.invocation_identity import RecordedInvocation
from orchestrator.observability.analytics.query.cache_shares import NO_TOKEN_SHARE, TokenShareBands
from orchestrator.observability.analytics.query.cost_cohorts import EMPTY_COST_COHORT, CostCohort
from orchestrator.observability.usage.cost_evidence import CostEvidence
from orchestrator.observability.usage.unpriced import UnpricedReason

RESULT_FIELD = "result"


def public_event_result(event_row: IssueEventRow) -> str | None:
    """Return an event result through the `result` name the page reads."""
    return event_row.event_result


@dataclass(frozen=True)
class StageBreakdown:
    """Per-`stage` aggregate row for the stage breakdown table.

    `count` covers every event row that carries the stage (so it includes `stage_enter` and
    `stage_evaluation` rows alongside `agent_exit`); `runs` narrows
    to the `event = 'agent_exit'` subset. `avg_duration_s` is None when no row in the window had a
    non-null `duration_s` for that stage.
    """

    stage: str
    count: int
    avg_duration_s: float | None = None
    cost: CostCohort = EMPTY_COST_COHORT
    total_tokens: int = 0
    unknown_token_runs: int = 0
    runs: int = 0
    bands: TokenShareBands = NO_TOKEN_SHARE


@dataclass(frozen=True)
class AgentExitRow:
    """One row of the recent-agent-exits overview table.

    `total_tokens` is the run's non-overlapping total, `None` where its
    evidence leaves it unknown. `cost` is the run's evidence as stored.
    `unpriced_reasons` is why its record says an unpriced cost has no
    complete amount, each reason beside its model. `invocation` is the process the run was,
    as its record named it; None where the row names none or holds an
    identity in no shape the current writer spells.
    """

    ts: datetime
    repo: str
    issue: int
    stage: str | None
    agent_role: str | None
    backend: str | None
    duration_s: float | None
    exit_code: int | None
    timed_out: bool | None
    review_round: int | None
    retry_count: int | None
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    cost: CostEvidence
    unpriced_reasons: tuple[UnpricedReason, ...] = ()
    invocation: RecordedInvocation | None = None


@dataclass(frozen=True)
class IssueSummaryRow:
    """One row of the date/repo-bounded issues overview table.

    `latest_stage` is the most recent non-null `stage`; pinned GitHub state remains authoritative.
    `cost` is the cohort the issue's runs fold to -- an empty one where
    it has none. `stated_cost_usd` is the measure the cost ranking orders
    on, read back as SQL ranked it: every amount the runs state, added
    across bases whatever their completeness, `None` where they state
    none.
    """

    repo: str
    issue: int
    event_count: int
    first_seen: datetime
    last_seen: datetime
    latest_stage: str | None
    agent_exits: int
    cost: CostCohort = EMPTY_COST_COHORT
    stated_cost_usd: float | None = None
    total_tokens: int = 0
    unknown_token_runs: int = 0
    max_review_round: int | None = None
    failed_agent_runs: int = 0
    max_retry_count: int | None = None


@dataclass(frozen=True)
class IssueEventRow:
    """One row of the per-issue event trace.

    The first nine fields are what the drill-down tabulates. `cost` is an
    `agent_exit` row's stored evidence, read as `AgentExitRow.cost` is,
    and `None` on every other event, which states no usage. The rest are
    what a `park_awaiting_human` record is correlated by: the promoted run
    columns it may carry (`agent_spec`, `session_id`, `resume_session_id`,
    `review_round`, `retry_count`, `timed_out`) and `extras`, the decoded
    blob the ingest routes every other field into -- a park's `reason`,
    `route`, `pr_number`, and `sha` among them.
    """

    ts: datetime
    event: str
    stage: str | None
    duration_s: float | None
    event_result: str | None
    agent_role: str | None
    backend: str | None
    exit_code: int | None
    cost: CostEvidence | None
    agent_spec: str | None = None
    session_id: str | None = None
    resume_session_id: str | None = None
    review_round: int | None = None
    retry_count: int | None = None
    timed_out: bool | None = None
    extras: dict[str, Any] = field(default_factory=dict)


setattr(IssueEventRow, RESULT_FIELD, property(public_event_result))
