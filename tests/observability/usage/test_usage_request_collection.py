# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How much of a stream one request collection covered: its status, its counts' scope, and the bounds it holds to."""

import dataclasses
import sys
import unittest
from decimal import Decimal
from types import MappingProxyType
from typing import Any
from unittest.mock import patch

from orchestrator.observability.usage import (
    event_stream,
    request_coverage as coverage,
    request_models as models,
    request_normalization as normalization,
    request_scan as scan,
)
from orchestrator.settings import agent_backends

_COMPLETE_EVENT = '{"event":"result","result":{}}'
_TWO_EVENTS = f"{_COMPLETE_EVENT}\n{_COMPLETE_EVENT}"
_TRUNCATED_FRAME = '{"event":"step_update","step_update":{"step_index":'
# A blank line, banner text, a frame cut short, one whole event, and a JSON value that is no event.
_MIXED_STDOUT = f"\nAntigravity CLI ready\n{_TRUNCATED_FRAME}\n{_COMPLETE_EVENT}\n[]"
# Lines the decoder itself refuses: a number past the interpreter's digit limit, and nesting past its depth.
_DIGITS = "1" * (sys.get_int_max_str_digits() + 1)
_TOO_MANY_DIGITS = f'{{"unrelated": {_DIGITS}}}'
_DEEP_NESTING = 200_000
_OPEN_ARRAYS = "[" * _DEEP_NESTING
_NESTED_TOO_DEEP = f'{{"unrelated": {_OPEN_ARRAYS}'
_REFUSED_STDOUT = f"{_TOO_MANY_DIGITS}\n{_NESTED_TOO_DEEP}\n{_OPEN_ARRAYS}\n{_COMPLETE_EVENT}"
# Number literals a float cannot hold exactly: too small, too precise, and an exponent past any Decimal.
_INEXACT_NUMBERS = '{"tiny": 1e-400, "precise": 1.0000000000000000001, "whole": 2.0, "past": 1e99999999999999999999}'
_EXACT_NUMBERS = MappingProxyType({
    "tiny": Decimal("1E-400"),
    "precise": Decimal("1.0000000000000000001"),
    "whole": Decimal("2.0"),
})
# Whitespace past a bound of one event's length: within as many characters again, and far past them.
_SHORT_SPACES = " " * (len(_COMPLETE_EVENT) - 1)
_LONG_SPACES = " " * 1000
_TAILS = (
    ("within the bound again", f"{_COMPLETE_EVENT}{_SHORT_SPACES}", {}),
    ("far past it", f"{_COMPLETE_EVENT}{_LONG_SPACES}", {coverage.SCAN_LIMIT: 1}),
)
_SEARCHER = "_NON_SPACE"
_REAL_SEARCHER = getattr(scan, _SEARCHER)
_LIMITS = scan.current_limits()
_TAIL_LIMITS = dataclasses.replace(_LIMITS, scan_chars=len(_COMPLETE_EVENT))
_METADATA_LIMIT = 8
_STORAGE = coverage.STORAGE_BUDGET
_STATUS = "status"
_SCAN_SCOPE = "scan_scope"
_COUNT_NAMES = ("observed_samples", "retained_samples", "observed_markers", "retained_markers")
_COMPLETE = MappingProxyType({normalization.INPUT: 1, normalization.CACHE_READ: 0, normalization.OUTPUT: 1})
_LINE = len(_COMPLETE_EVENT)
# Each bound, the events it lets a two-event stream decode, and the gap it records.
_BOUNDS = (
    ("line size", dataclasses.replace(_LIMITS, line_chars=_LINE - 1), 0, coverage.OVERSIZE_LINES),
    ("scanned characters", dataclasses.replace(_LIMITS, scan_chars=_LINE + 1), 1, coverage.SCAN_LIMIT),
    ("decoded events", dataclasses.replace(_LIMITS, events=1), 1, coverage.SCAN_LIMIT),
)
# Lines holding no object -- an array, banner text, whitespace alone, nothing at all, and a frame cut short -- and one
# event under a line bound of its own length: ended by a carriage return and a newline, or by a carriage return alone,
# and padded past the bound by a space before it, or by a carriage return before its ending.
_NO_OBJECT_LINES = ("[]", "Antigravity CLI ready", "   ", "", _COMPLETE_EVENT[:-1])
_ENDED_EVENT = f"{_COMPLETE_EVENT}\r\n"
_RETURN_ENDED_EVENT = f"{_COMPLETE_EVENT}\r"
_PADDED_EVENTS = (f" {_ENDED_EVENT}", f"{_RETURN_ENDED_EVENT}\r\n")
_NATIVE_LINES = (*_NO_OBJECT_LINES, _ENDED_EVENT, _RETURN_ENDED_EVENT, *_PADDED_EVENTS)
_DECODED_EVENT = MappingProxyType({"event": "result", "result": {}})
_UNDECODED = tuple(None for _ in _NO_OBJECT_LINES)
_NATIVE_DECODED = (*_UNDECODED, dict(_DECODED_EVENT), dict(_DECODED_EVENT), None, None)
_NATIVE_GAPS = MappingProxyType({
    coverage.MALFORMED_LINES: len(_NO_OBJECT_LINES),
    coverage.OVERSIZE_LINES: len(_PADDED_EVENTS),
})
_UNSUPPORTED = normalization.Reading(state=normalization.UNSUPPORTED)
# How an observation differs from a final, attributed, complete one; whether it is a subagent's; and its gaps.
_OBSERVATION_GAPS = (
    ("final and attributed", {}, False, []),
    ("provisional", {"status": models.PROVISIONAL}, False, [coverage.PROVISIONAL_USAGE]),
    ("unattributed", {"model": None}, False, [coverage.MODEL_UNATTRIBUTED]),
    ("subagent", {"model": None}, True, [coverage.SUBAGENT_MODEL_UNESTABLISHED]),
    ("no cache reads", {normalization.CACHE_READ: None}, False, [coverage.MISSING_COUNTERS]),
    ("negative input", {normalization.INPUT: -1}, False, [coverage.INVALID_COUNTERS]),
    ("thinking past output", {normalization.REASONING: 2}, False, [coverage.CONFLICTING_COUNTERS]),
    # A core field the profile has no counter for establishes no count: a request left unread, never a complete one.
    ("unsupported input", {normalization.INPUT: _UNSUPPORTED}, False, [coverage.UNSUPPORTED_COUNTERS]),
    ("unsupported output", {normalization.OUTPUT: _UNSUPPORTED}, False, [coverage.UNSUPPORTED_COUNTERS]),
)


def _attribution(model: str | None) -> models.RequestAttribution:
    return models.RequestAttribution(model, models.STREAM_MODEL if model else models.UNAVAILABLE)


def _observation(
    *,
    model: str | None = "m",
    status: str = models.FINAL,
    **counts: int | normalization.Reading | None,
) -> models.RequestObservation:
    """An observation of `counts`, each a raw count or a reading already taken."""
    readings = {
        counter: (
            count if isinstance(count, normalization.Reading)
            else normalization.Reading.of(count)
        )
        for counter, count in counts.items()
    }
    return models.RequestObservation(
        identity=models.RequestIdentity("c:1", models.CONVERSATION_STEP, conversation_id="c", step_index=1),
        position=0,
        branch_order=0,
        attribution=_attribution(model),
        usage=normalization.normalize(agent_backends.AGY, readings),
        raw=MappingProxyType({}),
        status=status,
        settlement="completed-frame",
    )


def _usage(reasons: dict, samples: int = 1, markers: int = 0) -> coverage.RequestUsage:
    marker = models.RequestMarker(models.MODEL_CHANGE, 0, model="b", previous_model="a")
    return coverage.RequestUsage(
        coverage.CollectionCoverage(MappingProxyType(reasons), scanned_lines=1),
        observations=(_observation(**_COMPLETE),) * samples,
        markers=(marker,) * markers,
    )


def _widest_search(searcher: Any) -> int:
    """The most characters any one recorded search looked through."""
    searches = searcher.search.call_args_list
    spans = [args[2] - args[1] for args, _ in searches]
    return max(spans, default=0)


def _gaps(overrides: dict, subagent: bool) -> list[str]:
    observation = _observation(**{**_COMPLETE, **overrides})
    return list(coverage.observation_gaps(observation, subagent=subagent))


class CollectionStatusTest(unittest.TestCase):
    """A status is read off the gaps the collection recorded, the most severe first."""

    def test_status_follows_the_most_severe_gap(self) -> None:
        cases = (
            ({}, 0, coverage.COMPLETE_EMPTY),
            ({}, 2, coverage.COMPLETE),
            ({coverage.MISSING_COUNTERS: 1}, 2, coverage.INCOMPLETE),
            ({_STORAGE: 1, coverage.MISSING_COUNTERS: 1}, 2, coverage.STORAGE_TRUNCATED),
            ({coverage.OVERSIZE_LINES: 1, _STORAGE: 1}, 2, coverage.SOURCE_LIMIT_TRUNCATED),
            ({coverage.NO_STREAM_EVENTS: 1, coverage.SCAN_LIMIT: 1}, 0, coverage.UNAVAILABLE),
            ({coverage.COLLECTOR_ERROR: 1}, 0, coverage.UNAVAILABLE),
            ({coverage.INVOCATION_UNATTRIBUTED: 1, coverage.MALFORMED_LINES: 1}, 0, coverage.UNAVAILABLE),
            ({coverage.NATIVE_READ_INTERRUPTED: 1, _STORAGE: 1}, 2, coverage.SOURCE_LIMIT_TRUNCATED),
            ({coverage.UNRECONCILED_USAGE: 1}, 2, coverage.INCOMPLETE),
            ({coverage.UNSUPPORTED_USAGE_SOURCE: 1}, 0, coverage.INCOMPLETE),
        )
        for reasons, observed, status in cases:
            with self.subTest(reasons=reasons, observed=observed):
                self.assertEqual(coverage.collection_status(reasons, observed), status)

    def test_partial_scans_never_claim_the_invocation(self) -> None:
        # A source that stopped answering partway is a partial scan; lines read that establish nothing of the
        # invocation -- a native log no proof places it in -- cover none of it, while a stream read through without
        # finding an event, or finding usage it could not reconcile or read a request from, still covers the whole.
        cases = (
            ({}, coverage.INVOCATION_SCOPE),
            ({coverage.CORRELATION_LIMIT: 1}, coverage.PARTIAL_SCOPE),
            ({coverage.SCAN_LIMIT: 1}, coverage.PARTIAL_SCOPE),
            ({coverage.NATIVE_READ_INTERRUPTED: 1}, coverage.PARTIAL_SCOPE),
            ({coverage.INVOCATION_UNATTRIBUTED: 1}, coverage.NO_SCOPE),
            ({coverage.NATIVE_IDENTITY_UNPROVEN: 1}, coverage.NO_SCOPE),
            ({coverage.NO_STREAM_EVENTS: 1}, coverage.INVOCATION_SCOPE),
            ({coverage.UNRECONCILED_USAGE: 1, coverage.UNSUPPORTED_USAGE_SOURCE: 1}, coverage.INVOCATION_SCOPE),
        )
        for reasons, scope in cases:
            with self.subTest(reasons=reasons):
                summary = _usage(reasons).summary(1, 0)
                self.assertEqual(summary[_SCAN_SCOPE], scope)
                self.assertEqual(summary["observed_samples"], 1)
        failed = coverage.RequestUsage.failed().summary(0, 0)
        self.assertEqual(failed["reasons"], {coverage.COLLECTOR_ERROR: 1})
        self.assertEqual(failed[_STATUS], coverage.UNAVAILABLE)
        self.assertEqual(failed[_SCAN_SCOPE], coverage.NO_SCOPE)

    def test_dropped_entries_are_a_counted_gap(self) -> None:
        usage = _usage({coverage.NO_TERMINAL_RESULT: 1}, samples=3, markers=2)
        kept = usage.summary(1, 1)
        self.assertEqual(kept["reasons"], {coverage.NO_TERMINAL_RESULT: 1, _STORAGE: 3})
        self.assertEqual(kept[_STATUS], coverage.STORAGE_TRUNCATED)
        counts = [kept[name] for name in _COUNT_NAMES]
        self.assertEqual(counts, [3, 1, 2, 1])
        self.assertEqual(usage.to_dict()["coverage"], usage.summary(3, 2))

    def test_each_observation_names_its_own_gaps(self) -> None:
        for name, overrides, subagent, expected in _OBSERVATION_GAPS:
            with self.subTest(name):
                self.assertEqual(_gaps(overrides, subagent), expected)


class BoundedScanTest(unittest.TestCase):
    """The collector's own pass over stdout reads within its bounds and records what it left out."""

    def test_events_keep_their_stdout_line(self) -> None:
        events = scan.scan_events(_MIXED_STDOUT, _LIMITS)
        self.assertEqual([position for position, _ in events.events], [3])
        self.assertEqual((events.scanned_lines, events.skipped_lines), (4, 3))
        # Banner text and a bare JSON array are no frames; an object that does not decode is a damaged one.
        self.assertEqual(events.gaps, {coverage.MALFORMED_LINES: 1})

    def test_each_bound_stops_or_skips_and_says_so(self) -> None:
        for name, limits, decoded, gap in _BOUNDS:
            with self.subTest(name):
                events = scan.scan_events(_TWO_EVENTS, limits)
                self.assertEqual(len(events.events), decoded)
                self.assertIn(gap, events.gaps)

    def test_a_stream_within_its_bounds_is_whole(self) -> None:
        exact = scan.scan_events(_COMPLETE_EVENT, dataclasses.replace(_LIMITS, events=1))
        self.assertEqual(len(exact.events), 1)
        self.assertFalse(exact.gaps)
        # Whitespace past the scanned characters is nothing the bound left unread.
        trailing = scan.scan_events(f"{_COMPLETE_EVENT}\n \n", dataclasses.replace(_LIMITS, scan_chars=_LINE))
        self.assertFalse(trailing.gaps)

    def test_lines_decode_apart_from_run_parsers(self) -> None:
        # An object line the decoder refuses could have been an event; a refused array never could.
        events = scan.scan_events(_REFUSED_STDOUT, _LIMITS)
        self.assertEqual([position for position, _ in events.events], [3])
        self.assertEqual(events.gaps, {coverage.MALFORMED_LINES: 2})
        # The scan keeps each number literal as the Decimal it spells, and one no Decimal holds as NaN, never raising.
        event = scan.decode_event(_INEXACT_NUMBERS)
        self.assertEqual({name: event[name] for name in _EXACT_NUMBERS}, dict(_EXACT_NUMBERS))
        self.assertTrue(event["past"].is_nan())
        # The run parsers' shared decoder reads the same line through floats.
        baseline = event_stream.iter_events(_INEXACT_NUMBERS)[0]
        self.assertEqual({type(baseline[name]) for name in _EXACT_NUMBERS}, {float})
        self.assertEqual(baseline["tiny"], 0)

    def test_the_tail_is_read_within_the_bound(self) -> None:
        # However long the whitespace past the scanned characters, no more of it than the bound is searched: a tail
        # within as many characters again is whitespace and no gap, and output going on past that is taken as unread.
        for name, stdout, gaps in _TAILS:
            with self.subTest(name), patch.object(scan, _SEARCHER, wraps=_REAL_SEARCHER) as non_space:
                events = scan.scan_events(stdout, _TAIL_LIMITS)
                self.assertLessEqual(_widest_search(non_space), _TAIL_LIMITS.scan_chars)
                self.assertEqual(dict(events.gaps), gaps)

    def test_native_lines_decode_strictly(self) -> None:
        # A native log holds JSON objects alone, so a line holding none -- whitespace alone included -- is malformed,
        # and the line bound holds a line as handed over short of its one line ending, so padding makes one oversize,
        # carriage returns before that ending included; each line is counted where it stands, and nothing is kept.
        events = scan.EventScan(dataclasses.replace(_LIMITS, line_chars=_LINE))
        decoded = tuple(map(events.counted, _NATIVE_LINES))
        self.assertEqual(decoded, _NATIVE_DECODED)
        self.assertEqual(events.gaps, _NATIVE_GAPS)
        self.assertEqual(events.scanned_lines, len(decoded))
        self.assertEqual(events.unread_lines, events.skipped_lines)
        self.assertEqual(events.skipped_lines, decoded.count(None))
        self.assertEqual(events.events, [])

    def test_bad_metadata_is_dropped_and_counted(self) -> None:
        # A string too long is dropped whole, never cut, and a value that is no string is malformed: each is counted
        # apart, while an empty or absent value is simply nothing given.
        metadata = scan.Metadata(_METADATA_LIMIT)
        given = ("short", "x" * (_METADATA_LIMIT + 1), 7, ["list"], "", None)
        kept = [metadata.text(raw) for raw in given]
        self.assertEqual(kept, ["short", None, None, None, None, None])
        self.assertEqual((metadata.oversize, metadata.malformed), (1, 2))
