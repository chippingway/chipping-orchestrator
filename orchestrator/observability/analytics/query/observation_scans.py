# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The two scans a review usefulness read is answered from: the observation records, and the runs they name.

What each selects, and what joins a run to a record, is in the review usefulness read section
behind `docs/observability.md#analytics-database-analytics-db`.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, NamedTuple

from orchestrator.observability.analytics.invocation_identity import RecordedInvocation, recorded_invocation
from orchestrator.observability.analytics.observations import records, reviews
from orchestrator.observability.analytics.query import (
    agent_exits as _exits,
    conditions as _conditions,
    cost_cohorts as _cohorts,
    predicates as _predicates,
    raw_values as _raw,
)
from orchestrator.observability.analytics.query.execution import ReadQuery
from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.analytics.query.review_models import StoredText
from orchestrator.observability.analytics.query.usefulness_models import AgentRun

# The observation version this read takes as current. The writer's own version
# is not imported: a record a later writer versions apart is a format this read
# was never taught, whatever it is called.
READ_VERSION = 1

OBSERVATION_EVENTS = (
    records.TASK_SNAPSHOT_EVENT,
    reviews.REVIEW_BATCH_EVENT,
    reviews.REVIEW_FINDING_EVENT,
    reviews.FINDING_ASSESSMENT_EVENT,
    records.DIAGNOSTIC_EVENT,
)

# The run's cost cells first, then the cells `_RunCells` names, in its order.
_RUN_COLUMNS = (
    f"{_cohorts.EVENT_RUN_COST_SQL}, {_exits.STORED_INVOCATION_SQL}, "
    "agent_role, duration_s, exit_code, timed_out, total_tokens, input_tokens, output_tokens"
)


class _RunCells(NamedTuple):
    """The cells of a run row past its cost, which unpack strictly: a row of another width raises."""

    identity: Any
    agent_role: str | None
    duration_s: Any
    exit_code: Any
    timed_out: Any
    total_tokens: Any
    input_tokens: Any
    output_tokens: Any


@dataclass(frozen=True)
class ObservedRecord:
    """One observation record: its event, the fields its blob holds, and the repository and issue it is stored under."""

    event: str
    fields: Mapping[str, Any]
    repo: str | None = None
    issue: int | None = None

    @classmethod
    def stored(cls, event: str, repo: str | None, issue: Any, extras: Any) -> ObservedRecord:
        """The record a scanned row holds: its event, the repository and issue it was stored under, and its blob."""
        return cls(event, _raw.json_object(extras), repo, _raw.int_or_none(issue))

    @property
    def current(self) -> bool:
        return self.whole("observation_version") == READ_VERSION

    @property
    def source(self) -> RecordedInvocation | None:
        """The invocation the record came from; None where it names none in the writer's shape."""
        return recorded_invocation(self._lookup(("source",)))

    def text(self, *path: str) -> str | None:
        """The non-empty string at `path`; None for anything else."""
        found = self._lookup(path)
        return found if isinstance(found, str) and found else None

    def whole(self, *path: str) -> int | None:
        """The whole number at `path`, never a boolean; None for anything else."""
        found = self._lookup(path)
        if isinstance(found, int) and not isinstance(found, bool):
            return found
        return None

    def stored_text(self, name: str) -> StoredText | None:
        """The bounded text the record keeps at `name`; None where it holds no object there."""
        if not isinstance(self._lookup((name,)), dict):
            return None
        kept = self.text(name, "text")
        chars = self.whole(name, "chars")
        truncated = self._lookup((name, "truncated")) is True
        return StoredText(kept, chars, truncated)

    def _lookup(self, path: Sequence[str]) -> Any:
        found: Any = self.fields
        for name in path:
            if not isinstance(found, dict):
                return None
            found = found.get(name)
        return found


def observation_records(query: ReadQuery, filters: WindowFilters) -> list[ObservedRecord]:
    """Every observation record the filters select, oldest first."""
    where, bindings = _observation_where(filters)
    rows = query.select(
        f"SELECT event, repo, issue, extras FROM analytics_events{where} ORDER BY ts ASC, id ASC",
        bindings,
    )
    return [ObservedRecord.stored(*row) for row in rows]


def recorded_runs(query: ReadQuery, filters: WindowFilters) -> dict[RecordedInvocation, AgentRun]:
    """The run record of each invocation the observations the filters select name, keyed by that invocation."""
    where, bindings = _observation_where(filters)
    rows = query.select(
        f"SELECT {_RUN_COLUMNS} FROM analytics_events "
        f"WHERE {_conditions.AGENT_EXIT_CONDITION} AND extras->'invocation' IN "
        f"(SELECT extras->'source' FROM analytics_events{where}) "
        "ORDER BY ts ASC, id ASC",
        bindings,
    )
    return _first_runs(rows)


def _observation_where(filters: WindowFilters) -> tuple[str, list[Any]]:
    """The window, repository, and issue selected, over the observation events alone."""
    return _predicates.build_window_where(replace(filters, events=OBSERVATION_EVENTS, stages=None))


def _first_runs(rows: list[tuple]) -> dict[RecordedInvocation, AgentRun]:
    """Each identified run row's record, the first of each invocation alone."""
    runs: dict[RecordedInvocation, AgentRun] = {}
    for row in rows:
        run = _agent_run(row)
        if run is not None:
            runs.setdefault(run.invocation, run)
    return runs


def _agent_run(row: Sequence[Any]) -> AgentRun | None:
    """One run row's record; None where its decoded identity is not in the writer's shape."""
    cells = _RunCells(*row[_cohorts.COST_COHORT_WIDTH:])
    invocation = recorded_invocation(_raw.decoded_json(cells.identity))
    if invocation is None:
        return None
    return AgentRun(
        invocation,
        recorded=True,
        agent_role=cells.agent_role,
        duration_s=_raw.float_or_none(cells.duration_s),
        exit_code=_raw.int_or_none(cells.exit_code),
        timed_out=_raw.bool_or_none(cells.timed_out),
        total_tokens=_raw.int_or_none(cells.total_tokens),
        input_tokens=_raw.int_or_none(cells.input_tokens),
        output_tokens=_raw.int_or_none(cells.output_tokens),
        cost=_cohorts.cost_cohort(row),
    )
