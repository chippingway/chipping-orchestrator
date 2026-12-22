# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Codex usage pricing and run summary.

A run's authoritative record is the last one its stdout printed, summing every request of the thread. Where the native
session log sized every request of the invocation, and those requests add up to that record
(`codex_requests.sized_requests`), the run's estimate is each request priced on its own at the tier its input reaches,
summed and rounded to the ten decimal places the analytics database keeps an amount to: a request above a row's
threshold pays the long-context rates for itself alone. Otherwise it is the record priced on its own
(`codex_requests.CodexUsageRow.price`): every record sums the run's requests, so a difference between two of them sizes
no request, and pricing the last one once charges no request twice. Where the estimate has no price, the reasons it
states are the run's, and so is the floor it states beside them, rounded to those places too: the run's cost is then
`incomplete`, that floor its estimate's contribution, and a CLI-reported amount, an explicit zero included, still
outranks both.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from orchestrator.observability.usage import (
    codex_requests,
    codex_rows,
    cost_evidence,
    event_stream,
    protocol,
    token_evidence,
    unpriced,
)

if TYPE_CHECKING:
    from orchestrator.observability.usage.metrics import UsageMetrics
    from orchestrator.observability.usage.request_coverage import RequestUsage


# The analytics database keeps an amount to ten decimal places (`NUMERIC(20, 10)`). A sum of request prices carries
# floating-point residue past them, so it is rounded to them: the figure a viewer rounds off the record to the cent is
# then the one the dashboard rounds off the amount read back from that database.
_STORED_PLACES = 10
TURN_COMPLETE_RE = re.compile(r"turn[_ -]?complete|turncomplete", re.IGNORECASE)

# The counter each token class of a usage record is serialized under.
COUNTER_NAMES = MappingProxyType({
    protocol.INPUT: protocol.INPUT_TOKENS,
    protocol.CACHED: protocol.CACHED_TOKENS,
    protocol.OUTPUT: protocol.OUTPUT_TOKENS,
})


def price_run(
    model: str | None,
    usage_events: list[protocol.CodexUsageEvent],
    requests: RequestUsage | None = None,
) -> unpriced.Pricing:
    """The run priced as `model`: each request `requests` sizes, where they add up to the authoritative record -- the
    last of `usage_events` -- else that record on its own; none is no usage."""
    if not usage_events:
        return unpriced.Pricing()
    priced_as = model or protocol.UNKNOWN
    record = usage_events[-1][1]
    sized = codex_requests.sized_requests(priced_as, requests, record)
    if sized is None:
        priced = codex_requests.CodexUsageRow(priced_as, record).price()
        return replace(priced, floor=_stored(priced.floor))
    # Summed exactly: rounded to the stored places next, an in-order sum's residue could change the cent with the order.
    summed = unpriced.summed(
        (request.price(one_request=True) for request in sized), exact=True,
    )
    return unpriced.Pricing(_stored(summed.estimate), summed.unpriced, _stored(summed.floor))


def _stored(contribution: cost_evidence.CostContribution | None) -> cost_evidence.CostContribution | None:
    """`contribution` at the decimal places the analytics database keeps an amount to; None stays None."""
    if contribution is None:
        return None
    return replace(contribution, amount_usd=round(contribution.amount_usd, _STORED_PLACES))


def reported_turn_count(events: list[dict[str, Any]]) -> int | None:
    reported: int | None = None
    for event in events:
        for payload in event_stream.walk_objects(event):
            turns_value = payload.get("num_turns")
            if isinstance(turns_value, (int, float)):
                reported = int(turns_value)
    return reported


def completed_turn_count(events: list[dict[str, Any]]) -> int | None:
    count = 0
    for event in events:
        event_type = event.get(protocol.TYPE)
        if isinstance(event_type, str) and TURN_COMPLETE_RE.search(event_type):
            count += 1
    return count or None


def turn_count(events: list[dict[str, Any]]) -> int | None:
    reported = reported_turn_count(events)
    if reported is not None:
        return reported
    return completed_turn_count(events)


def last_record_evidence(usage_events: list[protocol.CodexUsageEvent]) -> token_evidence.TokenEvidence:
    """The counters the last of `usage_events` reports a count for, its cached input sitting within its input."""
    if not usage_events:
        return token_evidence.TokenEvidence((), token_evidence.WITHIN_INPUT)
    last_record = usage_events[-1][1]
    # A cache write is read for the estimate alone, so no counter observes it.
    counted = (COUNTER_NAMES[token_class] for token_class in last_record if token_class in COUNTER_NAMES)
    return token_evidence.TokenEvidence.reporting(counted, token_evidence.WITHIN_INPUT)


@dataclass(frozen=True)
class CodexUsageSummary:
    """One run's cumulative usage: the records that counted tokens, the authoritative total, and what it observed.

    The total is the last record reporting any tokens. The observation is that record's, or -- when every record
    reports only zeros -- that of the last record reporting a count at all, since those zeros were reported rather
    than missing and a block reporting none says nothing of them. Its cached input is the part of its input count
    served from cache, so it sits within that count. `requests` is the run's request usage collection, which prices
    the run only where it sizes every request of that total; it sets no counter.
    """

    events: list[dict[str, Any]]
    usage_events: list[protocol.CodexUsageEvent]
    usage: protocol.TokenBucket
    model: str | None
    observed: token_evidence.TokenEvidence
    requests: RequestUsage | None = None

    @classmethod
    def build(
        cls,
        events: list[dict[str, Any]],
        fallback_model: str | None,
        requests: RequestUsage | None = None,
    ) -> CodexUsageSummary:
        printed = codex_rows.codex_usage_events(events)
        usage_events = [usage_event for usage_event in printed if any(usage_event[1].values())]
        last_model, usage = codex_rows.last_codex_usage(usage_events)
        return cls(
            events=events,
            usage_events=usage_events,
            usage=usage,
            model=codex_rows.codex_select_model(events, last_model, fallback_model),
            observed=last_record_evidence(usage_events or [usage_event for usage_event in printed if usage_event[1]]),
            requests=requests,
        )

    def apply(self, metrics: UsageMetrics) -> None:
        metrics.input_tokens = self.usage[protocol.INPUT]
        metrics.cached_tokens = self.usage[protocol.CACHED]
        metrics.output_tokens = self.usage[protocol.OUTPUT]
        metrics.token_evidence = self.observed
        if self.model is not None:
            metrics.models = (self.model,)
        pricing = price_run(self.model, self.usage_events, self.requests)
        metrics.apply_cost(
            event_stream.select_cost(
                event_stream.find_last_reported_cost(self.events),
                pricing.estimate,
                bool(self.usage_events),
                pricing.floor,
            ),
            pricing.unpriced,
        )
        metrics.turns = turn_count(self.events)
