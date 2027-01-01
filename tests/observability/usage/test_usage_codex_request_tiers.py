# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A Codex run priced per request where its native session log sizes every one, else on its stdout record.

Each sized request pays the tier its own input reaches, so a run summing past a row's threshold is priced whatever its
cumulative input, and one request past it pays the long-context rates for itself alone. Where all the estimate lacks is
the cache writes' count, the run states a floor beside that reason, a subtotal whose `cost_usd` stays null. A collection
that is absent, short of `complete`, or whose requests do not add up to the stdout record leaves the record rule.
"""

import json
import operator
import unittest
from dataclasses import replace
from decimal import Decimal
from types import MappingProxyType

from orchestrator.observability.analytics.sync import columns as _sync_columns, evidence as _sync_evidence
from orchestrator.observability.dashboard import spend_text as _spend_text
from orchestrator.observability.usage import (
    cost_evidence as _cost,
    cost_text as _cost_text,
    metrics as _metrics,
    protocol as _protocol,
    request_coverage as _coverage,
    unpriced as _unpriced,
)
from tests.observability.usage import (
    usage_codex_events as _codex,
    usage_codex_pricing_cases as _tiers,
    usage_codex_request_cases as _requests,
    usage_jsonl_helpers as _jsonl,
    usage_test_values as _usage_cases,
)

_PLACES = 9
_GPT_FIVE_FIVE = "gpt-5.5"
_ASTRA = _tiers.REVIEW_MODEL
_THRESHOLD = 272_000
_INPUT = _protocol.INPUT
_CACHED = _protocol.CACHED
_OUTPUT = _protocol.OUTPUT
# Per-million rates by class: each model's base rates, then the long-context rates its requests past 272,000 pay.
_BASE_RATES = MappingProxyType({
    _GPT_FIVE_FIVE: {_INPUT: 5, _CACHED: 0.5, _OUTPUT: 30},
    _ASTRA: {_INPUT: 8, _CACHED: 0.4, _OUTPUT: 40},
})
_LONG_CONTEXT_RATES = MappingProxyType({
    _GPT_FIVE_FIVE: {_INPUT: 10, _CACHED: 1, _OUTPUT: 45},
    _ASTRA: {_INPUT: 16, _CACHED: 0.8, _OUTPUT: 60},
})
_MISSING_COUNT = (_unpriced.MISSING_CACHE_WRITE_COUNT,)
# The classes a request with no cache write is billed in: its uncached input, its cached input, and its output.
_BILLED = (_INPUT, _CACHED, _OUTPUT)
_INDETERMINATE = _unpriced.UnpricedReason(_ASTRA, _unpriced.INDETERMINATE_REQUEST_TIER)
# What a floored run's cost reads as: a subtotal under no `cost_source` of its own, its `cost_usd` null.
_FLOORED = (_cost.INCOMPLETE, _usage_cases.UNKNOWN_COST_SOURCE, None)
_ESTIMATED = (_cost.COMPLETE, _usage_cases.ESTIMATED_COST_SOURCE)

# Requests summing past the threshold: two exactly at it, and one past it beside two under it.
_AT_THRESHOLD = ((_THRESHOLD, 200_000, 0, 900), (_THRESHOLD, 260_000, 0, 400))
_ONE_PAST = (
    (300_000, 200_000, 0, 1000),
    (100_000, 90_000, 0, 500),
    (200_000, 150_000, 0, 700),
)
# Requests reading nothing from cache, one past the threshold, whose samples report no cache-read count at all.
_UNREAD = ((300_000, 0, 0, 1000), (100_000, 0, 0, 500))
_TOKEN_COUNTS = slice(2, -1)
_CACHED_FIELD = _requests.COUNTERS[1]
# Two requests whose floors on GPT-6.3 Astra, $0.10 and $0.045, sum to a half cent, which the analytics database keeps
# to its ten decimal places.
_HALF_CENT = ((10_000, 0, 0, 500), (12_600, 8_000, 0, 125))
_STORED_SCALE = Decimal("1e-10")
# Long-context requests on GPT-6.3 Astra floored at $5.26 and $4.90, 350 of each, then one at $4.825: added one at a
# time, the two orders drift apart by more than the ten places the run's amount is rounded to.
_EACH = 350
_DEARER = ((325_000, 0, 0, 1000),) * _EACH
_CHEAPER = ((302_500, 0, 0, 1000),) * _EACH
_LAST = ((300_625, 0, 0, 250),)
_ORDERINGS = (
    ("dearer first", _DEARER + _CHEAPER + _LAST),
    ("cheaper first", _CHEAPER + _DEARER + _LAST),
)
_ORDERED_FLOOR_USD = 3560.825
# A stdout record on GPT-6 Luna whose floor, $0.015, a half cent, its rates price with floating-point residue; and the
# collections that leave it priced on that record alone.
_LUNA = "gpt-6-luna"
_LUNA_STDOUT = _tiers.stdout(((149_509, 10, 0, 100),))
_UNSIZING = (("no collection", None), ("a collector that failed", _coverage.RequestUsage.failed()))
_OPENAI_COLUMN = _sync_columns.COST_AMOUNT_COLUMNS[_cost.OPENAI_API_ESTIMATE]
_REVIEW = _tiers.review_requests()
_REVIEW_STDOUT = _tiers.stdout(_REVIEW)
_RESUMED_STDOUT = _tiers.stdout(_REVIEW, resumed=True)
_REVIEW_LINES = _tiers.log_lines(_REVIEW)
_UNENDED = _tiers.collection(_REVIEW_LINES[:-1], _REVIEW_STDOUT)
_RESUMED = _tiers.collection(_REVIEW_LINES, _RESUMED_STDOUT)
# Each run, the model it is priced as, and the reasons it states beside its amount: none for a complete estimate, the
# write count alone for a floor. The review shape is priced the same way, beside its fixed floor, on its own.
_TIERED_RUNS = (
    ("every request at the threshold", _AT_THRESHOLD, _GPT_FIVE_FIVE, ()),
    ("one request past it", _ONE_PAST, _GPT_FIVE_FIVE, ()),
    ("one request past it on a model charging writes", _ONE_PAST, _ASTRA, _MISSING_COUNT),
)
# Collections that size no request of the run's stdout record, beside that stdout: one whose collector failed, one
# whose turn never ended, and requests a resumed run's record also sums the invocations before them beside.
_UNSIZED = (
    ("a collector that failed", _REVIEW_STDOUT, _coverage.RequestUsage.failed()),
    ("a turn that never ended", _REVIEW_STDOUT, _UNENDED),
    ("a resumed run's record", _RESUMED_STDOUT, _RESUMED),
)


def _billed(request: _tiers.Request) -> tuple[int, int, int]:
    """A request with no cache write by the class each of its tokens is billed in, in `_BILLED` order."""
    whole, cached, _, output = request
    return whole - cached, cached, output


def _request_cost(model: str, request: _tiers.Request) -> float:
    """What one request with no cache write costs at the tier its input reaches."""
    rates = (_LONG_CONTEXT_RATES if request[0] > _THRESHOLD else _BASE_RATES)[model]
    unit_rates = (rates[token_class] for token_class in _BILLED)
    return sum(map(operator.mul, unit_rates, _billed(request))) / _usage_cases.TOKENS_PER_MILLION


def _without_reads(lines: tuple[str, ...]) -> tuple[str, ...]:
    """`lines` with every `token_count` reporting no cache-read count for its own request."""
    edited = list(lines)
    for position in range(len(lines))[_TOKEN_COUNTS]:
        event = json.loads(lines[position])
        event["payload"]["info"]["last_token_usage"].pop(_CACHED_FIELD)
        edited[position] = json.dumps(event)
    return tuple(edited)


def _read_back(metrics: _metrics.UsageMetrics) -> _cost.CostEvidence:
    """The run's cost as the dashboard reads it back: its estimate's column as `NUMERIC(20, 10)` stores it."""
    cost = metrics.cost_evidence
    amount = _sync_evidence.derived_columns({"event": "agent_exit", **metrics.to_dict()})[_OPENAI_COLUMN]
    stored = float(Decimal(str(amount)).quantize(_STORED_SCALE))
    contribution = replace(cost.contributions[0], amount_usd=stored)
    return replace(cost, contributions=(contribution,))


def _sized(requests: tuple[_tiers.Request, ...], model: str, **options) -> _metrics.UsageMetrics:
    """The run whose native log sizes `requests`, priced as `model`, its stdout summing them unless told otherwise."""
    stdout = options.get("stdout") or _tiers.stdout(requests)
    lines = options.get("lines") or _tiers.log_lines(requests)
    collected = _tiers.collection(lines, stdout)
    return _metrics.parse_codex_usage(stdout, fallback_model=model, requests=collected)


class SizedRequestTierTest(unittest.TestCase):
    """Each request the native log sizes pays its own tier, and a floor stands where only the write count is missing."""

    def test_each_request_pays_its_own_tier(self) -> None:
        for description, requests, model, reasons in _TIERED_RUNS:
            with self.subTest(description):
                self._assert_tiered(_sized(requests, model), requests, model, reasons)

    def test_a_summed_amount_reads_back_alike(self) -> None:
        # The run's amount is the one the database stores for it, so the trajectory viewer, reading the record, and the
        # dashboard, reading the synced column back, round the same subtotal to the cent.
        metrics = _sized(_HALF_CENT, _ASTRA)
        read_back = _read_back(metrics)
        self.assertEqual(read_back, metrics.cost_evidence)
        self.assertEqual(_cost_text.cost_figure(metrics.cost_evidence), _spend_text.spend_figure(read_back))

    def test_a_summed_amount_holds_in_any_order(self) -> None:
        # The requests' floors are summed exactly before the run's amount is rounded, so either order states the floor
        # the rates give, not one past it.
        for description, requests in _ORDERINGS:
            with self.subTest(description):
                self.assertEqual(_sized(requests, _ASTRA).cost_evidence.total_usd, _ORDERED_FLOOR_USD)

    def test_the_record_read_count_holds(self) -> None:
        # The samples report no cache reads and the record counts none: the requests add up to it, so each read none,
        # and the floor stands at each request's own tier, the long-context one past the threshold included.
        metrics = _sized(_UNREAD, _ASTRA, lines=_without_reads(_tiers.log_lines(_UNREAD)))
        self._assert_tiered(metrics, _UNREAD, _ASTRA, _MISSING_COUNT)

    def test_the_review_shape_states_its_floor(self) -> None:
        # 68 requests summing to 10,150,726 input tokens, the CLI's zero write count on every block: each request is
        # priced at its own tier, the floor is the run's subtotal, and the write count it leaves unknown is its only
        # reason.
        metrics = _sized(_REVIEW, _ASTRA)
        serialized = metrics.to_dict()
        self._assert_tiered(metrics, _REVIEW, _ASTRA, _MISSING_COUNT)
        self.assertEqual(metrics.input_tokens, _tiers.REVIEW_INPUT)
        self.assertAlmostEqual(metrics.cost_evidence.total_usd, _tiers.REVIEW_FLOOR_USD, places=_PLACES)
        self.assertEqual(
            (serialized[_cost.COST_USD], serialized[_cost.COST_EVIDENCE][_cost.COMPLETENESS]),
            (None, _cost.INCOMPLETE),
        )
        self.assertEqual(
            serialized[_unpriced.UNPRICED_REASONS],
            [{_unpriced.MODEL: _ASTRA, _unpriced.REASON: _unpriced.MISSING_CACHE_WRITE_COUNT}],
        )

    def _assert_tiered(
        self,
        metrics: _metrics.UsageMetrics,
        requests: tuple[_tiers.Request, ...],
        model: str,
        reasons: tuple[str, ...],
    ) -> None:
        """`metrics` prices `requests` as `model`, each at its own tier, beside `reasons`; they pass the threshold."""
        cost = metrics.cost_evidence
        self.assertGreater(metrics.input_tokens, _THRESHOLD)
        self.assertAlmostEqual(
            cost.total_usd, sum(_request_cost(model, request) for request in requests), places=_PLACES,
        )
        self.assertEqual(cost.basis, _cost.OPENAI_API_ESTIMATE)
        self.assertEqual(
            metrics.unpriced_reasons, tuple(_unpriced.UnpricedReason(model, reason) for reason in reasons),
        )
        expected = _FLOORED if reasons else (*_ESTIMATED, cost.total_usd)
        self.assertEqual((cost.completeness, metrics.cost_source, metrics.cost_usd), expected)


class UnsizedRequestTest(unittest.TestCase):
    """A collection that does not size every request of the record leaves the record rule and its reasons."""

    def test_unsized_requests_keep_the_record_rule(self) -> None:
        # The record past the threshold leaves the tier indeterminate, and no floor stands beside that reason.
        for description, printed, collected in _UNSIZED:
            with self.subTest(description):
                metrics = _metrics.parse_codex_usage(printed, fallback_model=_ASTRA, requests=collected)
                expected = _metrics.parse_codex_usage(printed, fallback_model=_ASTRA)
                self.assertIn(_INDETERMINATE, metrics.unpriced_reasons)
                self.assertEqual(metrics.cost_evidence, _cost.CostEvidence(_cost.INCOMPLETE))
                self.assertEqual(metrics.to_dict(), expected.to_dict())

    def test_an_unsized_floor_reads_back_alike(self) -> None:
        # A floor priced on the stdout record alone, no collection sizing its requests, is the amount the database
        # stores for it too, so the viewer and the dashboard round the same subtotal to the cent.
        for description, collected in _UNSIZING:
            with self.subTest(description):
                metrics = _metrics.parse_codex_usage(_LUNA_STDOUT, fallback_model=_LUNA, requests=collected)
                read_back = _read_back(metrics)
                self.assertEqual(metrics.unpriced_reasons, (_unpriced.UnpricedReason(_LUNA, *_MISSING_COUNT),))
                self.assertEqual(read_back, metrics.cost_evidence)
                self.assertEqual(_cost_text.cost_figure(metrics.cost_evidence), _spend_text.spend_figure(read_back))

    def test_a_reported_amount_and_no_usage_hold(self) -> None:
        # The CLI's amount, a zero included, outranks the sized requests' floor, and a run printing no usage has none.
        for reported in (0, _usage_cases.CODEX_REPORTED_COST_USD):
            with self.subTest(reported=reported):
                report = json.dumps(_codex.task_complete(total_cost_usd=reported))
                printed = _jsonl.stdout_lines(_REVIEW_STDOUT, report)
                metrics = _sized(_REVIEW, _ASTRA, stdout=printed)
                self.assertEqual(
                    (metrics.cost_source, metrics.cost_usd, metrics.cost_evidence.basis),
                    (_usage_cases.REPORTED_COST_SOURCE, reported, _cost.CLI_REPORTED),
                )
                self.assertEqual(metrics.unpriced_reasons, ())
        silent = _sized(_REVIEW, _ASTRA, stdout=_requests.ONE_TURN_STDOUT, lines=_REVIEW_LINES)
        self.assertEqual(silent.cost_evidence, _cost.CostEvidence(_cost.NO_USAGE))
