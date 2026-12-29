# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One Claude usage row: the counts it holds, the lifetime of each cache write, and the request it covers.

The unknown-lifetime class is present exactly when a block establishes its whole write count, zero where every write
has its lifetime, except beside a contradicting split, where it holds the whole aggregate. How a write takes its
lifetime, and what each scope covers, is in the "Claude cache lifetimes" and "Claude request pricing" paragraphs behind
`docs/observability.md#usage-parser-orchestratorobservabilityusage`.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from orchestrator.observability.usage import prices, protocol, token_evidence, unpriced

# A block's cache writes by lifetime, None for a lifetime it reports no count of, and whether its split, an
# absent count zero, exceeds its aggregate.
CacheWrites = tuple[dict[str, int | None], bool]

MESSAGE = "message"
HANDBACK_OUTPUT = "handback-output"
RESULT_TOTAL = "result-total"

SETTLED_AT_START = "message-start"
SETTLED_BY_DELTA = "message-delta"
SETTLED_BY_MODEL_USAGE = "model-usage"
SETTLED_BY_HANDBACK = "handback"

CACHE_WRITE_CLASSES = (
    protocol.CACHE_WRITE_FIVE_MIN,
    protocol.CACHE_WRITE_ONE_HOUR,
    protocol.CACHE_WRITE_UNKNOWN_LIFETIME,
)
# Each lifetime's token class and the field the `cache_creation` split reports it under.
_LIFETIME_FIELDS = (
    (protocol.CACHE_WRITE_FIVE_MIN, "ephemeral_5m_input_tokens"),
    (protocol.CACHE_WRITE_ONE_HOUR, "ephemeral_1h_input_tokens"),
)
# A row establishes its request's prompt only when it reports all three parts of it.
_PROMPT_CLASSES = frozenset((protocol.INPUT, protocol.CACHE_READ, protocol.CACHE_WRITE_UNKNOWN_LIFETIME))


@dataclass(frozen=True)
class ClaudeUsageRow:
    """One usage row in stream order: its model, its counts by token class, and the scope those counts cover.

    `settlement` names the report the row's output count rests on, `SETTLED_AT_START` until a settlement names another.
    """

    ordinal: int
    model: str
    counts: protocol.TokenBucket
    scope: str = MESSAGE
    conflicting_writes: bool = False
    settlement: str = SETTLED_AT_START

    @property
    def prompt_tokens(self) -> int | None:
        """The prompt of the request the row is, or None where it establishes none."""
        one_request = self.scope == MESSAGE and not self.conflicting_writes
        if not one_request or not _PROMPT_CLASSES <= self.counts.keys():
            return None
        output = self.counts.get(protocol.OUTPUT, 0)
        return sum(self.counts.values()) - output

    def with_output(self, output: int, settlement: str) -> ClaudeUsageRow:
        return replace(self, counts={**self.counts, protocol.OUTPUT: output}, settlement=settlement)

    def price(self) -> unpriced.Pricing:
        """The row priced on its own as an Anthropic API estimate, or the reasons nothing establishes its price.

        Counts that contradict each other price on no model, so beside that only a model with no row is named.
        """
        if not self.conflicting_writes:
            return prices.claude_price(self.model, self.counts, self.prompt_tokens)
        reasons = [unpriced.INVALID_TOKEN_COUNTS]
        if prices.claude_row(self.model) is None:
            reasons.append(unpriced.MISSING_MODEL_PRICE)
        return unpriced.Pricing.refused((self.model,), reasons)


def cache_writes(usage: dict[str, Any]) -> CacheWrites:
    """The cache writes one usage block reports, by lifetime, and whether its split, an absent count zero, exceeds its
    aggregate."""
    aggregate = token_evidence.reported_count(usage.get("cache_creation_input_tokens"))
    by_lifetime = _lifetime_counts(usage)
    attributed = sum(count or 0 for count in by_lifetime.values())
    if aggregate is None and None not in by_lifetime.values():
        aggregate = attributed
    if aggregate is None:
        return by_lifetime, False
    if attributed > aggregate:
        return {protocol.CACHE_WRITE_UNKNOWN_LIFETIME: aggregate}, True
    return {**by_lifetime, protocol.CACHE_WRITE_UNKNOWN_LIFETIME: aggregate - attributed}, False


def cache_write_total(counts: protocol.TokenBucket) -> int:
    """Every cache write a bucket counts, whatever its lifetime."""
    return sum(counts.get(token_class, 0) for token_class in CACHE_WRITE_CLASSES)


def _lifetime_counts(usage: dict[str, Any]) -> dict[str, int | None]:
    cache_creation = usage.get("cache_creation")
    split = cache_creation if isinstance(cache_creation, dict) else {}
    return {
        token_class: _lifetime_count(split.get(field_name), usage.get(field_name))
        for token_class, field_name in _LIFETIME_FIELDS
    }


def _lifetime_count(*spellings: Any) -> int | None:
    """The first nonzero whole count among a lifetime's spellings, zero if its whole counts are all zero, else None."""
    counts = [count for count in map(_whole_count, spellings) if count is not None]
    return next((count for count in counts if count), counts[0] if counts else None)


def _whole_count(raw: Any) -> int | None:
    # A `Decimal` reads as a float, as `token_evidence.reported_count` reads one.
    number = float(raw) if isinstance(raw, Decimal) else raw
    if isinstance(number, bool) or not isinstance(number, (int, float)):
        return None
    # A float is a count only when it is a finite whole number: `is_integer` is false for a fraction, inf, and nan.
    if isinstance(number, float) and not number.is_integer():
        return None
    return int(number) if number >= 0 else None
