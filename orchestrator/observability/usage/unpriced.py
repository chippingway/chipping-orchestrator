# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Why an estimate leaves usage unpriced: the reasons an estimator records, each beside the model it concerns.

The vocabulary is closed, and a reader takes only the entries it writes. What each reason means, and which records carry
one, is in the "Why a run is unpriced" paragraphs behind
`docs/observability.md#usage-parser-orchestratorobservabilityusage`.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from orchestrator.observability.usage import cost_evidence, protocol

UNPRICED_REASONS = "unpriced_reasons"
MODEL = "model"
REASON = "reason"

MISSING_MODEL_PRICE = "missing-model-price"
INDETERMINATE_REQUEST_TIER = "indeterminate-request-tier"
MISSING_CACHE_WRITE_COUNT = "missing-cache-write-count"
MISSING_CACHE_WRITE_LIFETIME = "missing-cache-write-lifetime"
UNRATED_TOKEN_CLASS = "unrated-token-class"
INVALID_TOKEN_COUNTS = "invalid-token-counts"
MISSING_TOKEN_COUNT = "missing-token-count"
INDETERMINATE_RATE_PERIOD = "indeterminate-rate-period"
SUBAGENT_USAGE = "subagent-usage"
SEVERAL_MODELS = "several-models"

# A tuple, for the reason `cost_evidence.BASES` is one.
REASONS = (
    MISSING_MODEL_PRICE,
    INDETERMINATE_REQUEST_TIER,
    MISSING_CACHE_WRITE_COUNT,
    MISSING_CACHE_WRITE_LIFETIME,
    UNRATED_TOKEN_CLASS,
    INVALID_TOKEN_COUNTS,
    MISSING_TOKEN_COUNT,
    INDETERMINATE_RATE_PERIOD,
    SUBAGENT_USAGE,
    SEVERAL_MODELS,
)

# A class with no rate of its own whose tokens say more than that no rate was found.
_CLASS_REASONS = MappingProxyType({protocol.CACHE_WRITE_UNKNOWN_LIFETIME: MISSING_CACHE_WRITE_LIFETIME})


@dataclass(frozen=True, order=True)
class UnpricedReason:
    """One reason some of a run's usage of `model` has no estimate."""

    model: str
    reason: str

    @classmethod
    def from_dict(cls, raw: Any) -> UnpricedReason | None:
        """Read one serialized reason, or None when it is not one this vocabulary writes."""
        if not isinstance(raw, dict) or raw.get(REASON) not in REASONS:
            return None
        model = raw.get(MODEL)
        if not isinstance(model, str) or not model:
            return None
        return cls(model, raw[REASON])

    def to_dict(self) -> dict[str, str]:
        return {MODEL: self.model, REASON: self.reason}


@dataclass(frozen=True)
class Pricing:
    """What an estimator answers for some usage: its estimate, or the reasons it has none and any floor it states.

    A priced answer carries no reason and no floor, and an unpriced answer over some usage at least one reason, beside
    the least its usage can cost where the estimator bounds it (`floor`); an answer over no usage carries none of them.
    """

    estimate: cost_evidence.CostContribution | None = None
    unpriced: tuple[UnpricedReason, ...] = ()
    floor: cost_evidence.CostContribution | None = None

    @classmethod
    def refused(
        cls,
        models: Iterable[str],
        reasons: Iterable[str],
        floor: cost_evidence.CostContribution | None = None,
    ) -> Pricing:
        """The usage of each of `models` unpriced for each of `reasons`, each pair once and in order, beside `floor`."""
        pairs = itertools.product(models, reasons)
        return cls(None, _ordered(itertools.starmap(UnpricedReason, pairs)), floor)


def summed(pricings: Iterable[Pricing], *, exact: bool = False) -> Pricing:
    """Several answers added: their estimates summed where every one is priced, else every reason any of them states.

    An estimate is never partial, so one unpriced answer leaves the sum unpriced, and the sum of none is no usage. The
    unpriced sum states a floor only where every unpriced answer does: the priced answers' estimates and those floors
    added together. The amounts are added one by one in order, or, `exact`, in one correctly rounded sum that the same
    answers in any order reach alike.
    """
    reasons: list[UnpricedReason] = []
    parts: list[cost_evidence.CostContribution] = []
    floored = True
    for pricing in pricings:
        reasons.extend(pricing.unpriced)
        part = pricing.floor if pricing.unpriced else pricing.estimate
        if part is None:
            floored = floored and not pricing.unpriced
        else:
            parts.append(part)
    if not reasons:
        return Pricing(cost_evidence.CostContribution.total(parts, exact=exact))
    if not floored:
        return Pricing(None, _ordered(reasons))
    return Pricing(None, _ordered(reasons), cost_evidence.CostContribution.total(parts, exact=exact))


def unrated(rates: protocol.RateMap, bucket: protocol.TokenBucket) -> tuple[str, ...]:
    """Why `bucket` has no amount at `rates`: a reason for each class it charges that they publish no rate for.

    A class the bucket reports no tokens of costs nothing, so it needs no rate.
    """
    charged = {token_class for token_class, count in bucket.items() if count}
    missing = charged - rates.keys()
    named = {_CLASS_REASONS.get(token_class, UNRATED_TOKEN_CLASS) for token_class in missing}
    return tuple(sorted(named))


def stated_reasons(raw: Any) -> tuple[UnpricedReason, ...]:
    """The reasons a serialized `unpriced_reasons` value states, each once and in order.

    An entry this vocabulary does not write is no reason, and a value that is no list states none.
    """
    if not isinstance(raw, list):
        return ()
    read = (UnpricedReason.from_dict(entry) for entry in raw)
    return _ordered(reason for reason in read if reason is not None)


def _ordered(reasons: Iterable[UnpricedReason]) -> tuple[UnpricedReason, ...]:
    return tuple(sorted(set(reasons)))
