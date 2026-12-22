# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one Codex usage record establishes about the API requests it sums, the requests a native session log sizes, and
the estimate either is priced at.

`codex exec --json` prints usage on `turn.completed` alone, and on codex-cli 0.166.0 that block sums every API request
of the thread: each request of the turn, and on `exec resume` every request of the earlier invocations too. Its
`input_tokens` is the requests' whole input, `cached_input_tokens` the cache reads billed within it, and
`cache_write_input_tokens` the cache writes within it: the responses' `input_tokens_details.cache_write_tokens`
summed, their `cache_write_tokens_details` split by lifetime dropped, and printed as zero where a response reported
no write count at all. A record therefore never sizes one request. It bounds them, since none it sums has more input
than the whole.

A record's counts are by token class, a class it does not report having no key. Its input holds its cache reads and
its cache writes, the writes counted by lifetime -- 30-minute, 12-hour, or unknown -- and the unknown-lifetime class is
present exactly when the record establishes its whole write count. The CLI's flat field establishes it only when
positive, with every write of unknown lifetime: its zero is no evidence that nothing was written, and a negative count
is kept beside the others, so the record it contradicts prices nothing.

The requests themselves are sized in the native session log codex-cli writes beside stdout, one `token_count` per
request with that request's own counts (`request_codex`). `sized_requests` reads each as a row of the classes a record
counts -- its write count of zero no count at all, as the CLI's flat field is read -- only where the collection covered
the invocation whole (`complete`), observed every request's input and output, and its requests add up, class by class,
to the run's authoritative record. Short of that nothing sizes a request: no collection, one short of `complete`, or
requests summing to anything else, such as a resumed run whose record also sums the invocations it resumed. Where the
record reports a cache-read count, a request whose sample reports none read none: the requests that report one already
add up to it, and no count is negative.

The estimate follows OpenAI's cache accounting
(https://developers.openai.com/api/docs/guides/prompt-caching#monitor-cache-performance). A model whose row publishes
cache-write rates -- GPT-5.6 and later, at 1.25x ordinary input for the 30-minute lifetime and 2.5x for 12 hours --
bills as ordinary input what is left of the input once its reads and writes are taken out, and each write once, at its
own lifetime's rate, never the aggregate again. A write of unknown lifetime finds no rate there, and a record not
establishing its whole write count cannot separate its ordinary input, so neither has a price. A model before GPT-5.6
charges a cache write nothing of its own, so there a write is ordinary input. Reads and writes beyond the input
contradict it, and a negative count is no count: neither prices on any model. A request-tiered row prices one sized
request at the tier its own input reaches -- the base rates at or under the threshold, the tier's rates for the whole
request above it -- and a record at its base rates only where the record's input keeps every request at or under the
threshold; past it nothing says which of the requests crossed, so the record has no price.

A record or request with no price states every reason that applies (`unpriced`): its model having no active row, which
leaves no rates to read the rest at; its tier indeterminate; and -- read at the base rates where the tier is
indeterminate, since a tier's rates publish the classes its base rates do -- whatever its counts leave unestablished.
The observed GPT-6 Astra runs name two at once where nothing sizes their requests: a cumulative input past 272,000
tokens leaves the tier indeterminate, and the CLI's zero or missing write count leaves the cache-write count missing.

Where all its counts leave unestablished is its cache writes' count or lifetime, and it reports its cache reads, an
explicit zero included, it states a floor beside those reasons: its cache reads at the cached rate, its output at the
output rate, a write of a known lifetime at that lifetime's rate, a positive write count of no lifetime at the 30-minute
rate, and the rest of its uncached input at the input rate, each at the tier it is priced at. OpenAI bills each input
token at exactly one of the input, cached-input, or cache-write rates, and both write rates exceed the input rate, so no
split of those tokens costs less: the floor is the least the usage costs, never an amount for it. A usage reporting no
cache-read count leaves that split unknown -- any of its input may have been a cheaper cache hit -- so it states none.
No count or lifetime is assumed, and nothing past the floor is estimated; a record whose tier is indeterminate states
none.
"""

from __future__ import annotations

import collections
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

from orchestrator.observability.usage import (
    cost_evidence,
    prices,
    protocol,
    request_coverage,
    request_models,
    request_normalization as normalization,
    token_evidence,
    unpriced,
)

if TYPE_CHECKING:
    from orchestrator.observability.usage.price_catalogue import PriceRow

CACHE_WRITE_CLASSES = (
    protocol.CACHE_WRITE_THIRTY_MIN,
    protocol.CACHE_WRITE_TWELVE_HOUR,
    protocol.CACHE_WRITE_UNKNOWN_LIFETIME,
)
# A row publishing either rate charges each cache write at its lifetime's rate.
_LIFETIME_RATES = frozenset((protocol.CACHE_WRITE_THIRTY_MIN, protocol.CACHE_WRITE_TWELVE_HOUR))
# The reasons a floor bounds: all the counts leave unestablished is the cache writes' count or lifetime. A floor also
# needs the cache reads counted, since input that may have been a cache hit is no input-rate token.
_FLOORED_REASONS = frozenset((unpriced.MISSING_CACHE_WRITE_COUNT, unpriced.MISSING_CACHE_WRITE_LIFETIME))
# Each class a sized request counts, by the normalized field of its sample it is read off.
_REQUEST_FIELDS = MappingProxyType({
    protocol.INPUT: normalization.CONTEXT_INPUT_TOKENS,
    protocol.CACHED: normalization.CACHE_READ_TOKENS,
    protocol.CACHE_WRITE_UNKNOWN_LIFETIME: normalization.CACHE_WRITE_TOKENS,
    protocol.OUTPUT: normalization.OUTPUT_TOKENS,
})


@dataclass(frozen=True)
class CodexUsageRow:
    """One usage record or sized request: the model it is priced as and its counts by token class.

    A record's counts are summed over the requests it covers; a sized request's are its own.
    """

    model: str
    counts: protocol.TokenBucket

    @property
    def cache_writes(self) -> protocol.TokenBucket:
        """The record's cache writes by lifetime, a lifetime it reports no count of having no key."""
        reported = (token_class for token_class in CACHE_WRITE_CLASSES if token_class in self.counts)
        return {token_class: self.counts[token_class] for token_class in reported}

    @property
    def uncached_input(self) -> int:
        """The input left once the record's cache reads are taken out: its ordinary input and its cache writes."""
        reads = self.counts.get(protocol.CACHED, 0)
        return self.counts.get(protocol.INPUT, 0) - reads

    @property
    def ordinary_input(self) -> int:
        """The input left once the record's cache reads and every cache write it counts are taken out."""
        return self.uncached_input - sum(self.cache_writes.values())

    @property
    def consistent(self) -> bool:
        """Whether the counts can all be right: none negative, and the reads and writes no more than the input."""
        return min(self.ordinary_input, *self.counts.values()) >= 0

    def price(self, *, one_request: bool = False) -> unpriced.Pricing:
        """The usage priced as an OpenAI API estimate, or every reason nothing establishes its price beside any floor.

        `one_request` prices it as one sized request, at the tier its own input reaches; otherwise it is a record
        summing requests nothing sizes, priced at the base rates only where its input bounds each at the threshold.
        """
        row = prices.codex_row(self.model)
        if row is None:
            return unpriced.Pricing.refused((self.model,), (unpriced.MISSING_MODEL_PRICE,))
        prompt = self.counts.get(protocol.INPUT)
        rates = row.rates_for_request(prompt) if one_request else row.rates_for_requests_within(prompt)
        if rates is None:
            reasons = (unpriced.INDETERMINATE_REQUEST_TIER, *self.unpriced_at(row.rates))
            return unpriced.Pricing.refused((self.model,), reasons)
        return _priced(self, row, rates)

    def unpriced_at(self, rates: protocol.RateMap) -> tuple[str, ...]:
        """Why the record's counts establish no amount at `rates`; none where they do."""
        billed = self.billed_counts(rates)
        if billed is not None:
            return unpriced.unrated(rates, billed)
        if not self.consistent:
            return (unpriced.INVALID_TOKEN_COUNTS,)
        return (unpriced.MISSING_CACHE_WRITE_COUNT,)

    def billed_counts(self, rates: protocol.RateMap) -> protocol.TokenBucket | None:
        """The record's tokens by the class `rates` bill each at, or None where its counts cannot establish them."""
        by_lifetime = not _LIFETIME_RATES.isdisjoint(rates)
        whole_writes = protocol.CACHE_WRITE_UNKNOWN_LIFETIME in self.counts
        if not self.consistent or (by_lifetime and not whole_writes):
            return None
        if by_lifetime:
            return {**self.counts, protocol.INPUT: self.ordinary_input}
        return {**_without_writes(self.counts), protocol.INPUT: self.uncached_input}


def sized_requests(
    model: str,
    requests: request_coverage.RequestUsage | None,
    record: protocol.TokenBucket,
) -> tuple[CodexUsageRow, ...] | None:
    """Each request the native session log sized, priced as `model`, where they are every request `record` sums.

    None where no collection was made, it is short of `complete`, a sample does not size its whole request, or the
    requests do not add up to `record` in every class, a class one side does not count reading as zero on it. Adding up,
    a request whose sample counts no cache reads read none where `record` counts them, so it is priced on that zero.
    """
    if requests is None:
        return None
    observed = requests.observations
    counted = tuple(map(_request_counts, observed))
    status = request_coverage.collection_status(requests.coverage.reasons, len(observed))
    if status != request_coverage.COMPLETE or None in counted:
        return None
    total = sum(map(collections.Counter, counted), collections.Counter())
    if total != collections.Counter(record):
        return None
    established = {protocol.CACHED: 0} if protocol.CACHED in record else {}
    return tuple(CodexUsageRow(model, {**established, **counts}) for counts in counted)


def _request_counts(observation: request_models.RequestObservation) -> protocol.TokenBucket | None:
    """One request's counts by token class, as a record counts its own; None where the sample leaves it unsized.

    A sample sizes a request where it observed the whole request's input and output. A write count it holds no count of,
    such as the CLI's zero, has no key, as on a record.
    """
    if observation.scope != request_models.REQUEST_SCOPE:
        return None
    usage = observation.usage
    counts = {token_class: usage.count(field) for token_class, field in _REQUEST_FIELDS.items()}
    counts[protocol.CACHE_WRITE_UNKNOWN_LIFETIME] = counts[protocol.CACHE_WRITE_UNKNOWN_LIFETIME] or None
    if counts[protocol.INPUT] is None or counts[protocol.OUTPUT] is None:
        return None
    return token_evidence.reported_counts(counts)


def _priced(usage: CodexUsageRow, row: PriceRow, rates: protocol.RateMap) -> unpriced.Pricing:
    """`usage` at the `rates` its `row` charges it: their amount, or every reason it has none beside any floor."""
    billed = usage.billed_counts(rates)
    amount = None if billed is None else prices.priced_amount(rates, billed)
    if amount is not None:
        return unpriced.Pricing(_estimate(row, amount))
    reasons = usage.unpriced_at(rates)
    floor = None
    if protocol.CACHED in usage.counts and _FLOORED_REASONS.issuperset(reasons):
        floor = prices.priced_amount(rates, _floor_counts(usage))
    stated = None if floor is None else _estimate(row, floor)
    return unpriced.Pricing.refused((usage.model,), reasons, stated)


def _floor_counts(usage: CodexUsageRow) -> protocol.TokenBucket:
    """The least `usage` can be billed as: writes of no lifetime at the 30-minute rate, the rest of its uncached
    input as ordinary input, and every other class as it counts it."""
    writes = usage.cache_writes
    no_lifetime = writes.pop(protocol.CACHE_WRITE_UNKNOWN_LIFETIME, 0)
    thirty_min = writes.get(protocol.CACHE_WRITE_THIRTY_MIN, 0) + no_lifetime
    return {
        **_without_writes(usage.counts),
        **writes,
        protocol.CACHE_WRITE_THIRTY_MIN: thirty_min,
        protocol.INPUT: usage.ordinary_input,
    }


def _estimate(row: PriceRow, amount: float) -> cost_evidence.CostContribution:
    return cost_evidence.CostContribution(cost_evidence.OPENAI_API_ESTIMATE, amount, (row.verified_on,))


def _without_writes(counts: protocol.TokenBucket) -> protocol.TokenBucket:
    return {token_class: count for token_class, count in counts.items() if token_class not in CACHE_WRITE_CLASSES}
