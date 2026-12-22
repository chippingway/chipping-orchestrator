# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Codex pricing cases: the floor an unpriced estimate states, and an invocation whose native log sizes its requests.

An unpriced answer stating a floor is written as the reasons it names beside the tokens its floor bills by class
(`Floored`).

The invocation resumes the captured session after every captured one (`usage_codex_request_cases.APPENDED`): it appends
one turn naming its model, a `token_count` per request advancing the running sum the capture left by exactly that
request's counts, and the turn's end. Its stdout prints one `turn.completed` summing those requests, as a fresh run's
stdout sums its own; one also summing the requests the capture holds is what a resumed run prints, which the
invocation's requests do not add up to.

The review shape is a recorded 68-request review run on gpt-6.3-astra: 10,150,726 input tokens summed, of which
9,955,490 were served from cache and 195,236 not, 21,929 output tokens, the largest request 204,030 input tokens, and
the CLI's zero write count on every block. Its cached input at $0.40, its output at $40, and its uncached input at $8 a
million make a $6.421244 floor.
"""

from __future__ import annotations

import json
import operator
from collections.abc import Iterable
from typing import NamedTuple

from orchestrator.observability.usage import request_codex, request_coverage
from orchestrator.observability.usage.request_codex_scope import Invocation
from tests.observability.usage import usage_codex_native_capture as capture, usage_codex_request_cases as codex

# A request's input, the cached input within it, the cache writes within it, and its output.
Request = tuple[int, int, int, int]

REVIEW_MODEL = "gpt-6.3-astra"
REVIEW_REQUESTS = 68
REVIEW_LARGEST = 204_030
REVIEW_INPUT = 10_150_726
REVIEW_UNCACHED = 195_236
REVIEW_OUTPUT = 21_929
REVIEW_FLOOR_USD = 6.421244


class Floored(NamedTuple):
    """An unpriced answer stating a floor: the reasons it names, and the tokens its floor bills by class."""

    reasons: tuple[str, ...]
    billed: dict[str, int]


# What a usage record is priced at: the tokens an estimate bills by class, the reasons it has none, or those reasons
# beside the floor it states.
Unpriced = tuple[str, ...] | Floored
Answer = dict[str, int] | Unpriced


def spread(total: int, parts: int) -> tuple[int, ...]:
    """`total` split into `parts` whole counts, the first taking what does not divide evenly."""
    share, left = divmod(total, parts)
    return (share + left, *(share,) * (parts - 1))


def review_requests() -> tuple[Request, ...]:
    """The review shape's requests: the largest first, the rest of the input, uncached input, and output spread."""
    inputs = (REVIEW_LARGEST, *spread(REVIEW_INPUT - REVIEW_LARGEST, REVIEW_REQUESTS - 1))
    cached = tuple(map(operator.sub, inputs, spread(REVIEW_UNCACHED, REVIEW_REQUESTS)))
    unwritten = (0,) * REVIEW_REQUESTS
    return tuple(zip(inputs, cached, unwritten, spread(REVIEW_OUTPUT, REVIEW_REQUESTS), strict=True))


def log_lines(requests: Iterable[Request], model: str = REVIEW_MODEL) -> tuple[str, ...]:
    """The lines the invocation appends: its turn naming `model`, a `token_count` per request, and the turn's end."""
    running = codex.LAST_RUNNING
    lines = [
        codex.event(codex.TASK_STARTED, turn_id=codex.APPENDED_TURN),
        codex.line(codex.TURN_CONTEXT, {codex.TURN_ID: codex.APPENDED_TURN, "model": model}),
    ]
    for request in requests:
        own = (*request, 0, request[0] + request[-1])
        running = tuple(map(operator.add, running, own))
        lines.append(codex.token_count(running, own))
    lines.append(codex.event(codex.TASK_COMPLETE, turn_id=codex.APPENDED_TURN))
    return tuple(lines)


def stdout(requests: Iterable[Request], *, resumed: bool = False) -> str:
    """The invocation's stdout: its turn, and a `turn.completed` summing `requests`, and the capture's if `resumed`."""
    summed = [sum(counts) for counts in zip(*requests, strict=True)]
    if resumed:
        summed = list(map(operator.add, summed, codex.LAST_RUNNING[:4]))
    usage = dict(zip(codex.COUNTERS[:4], summed, strict=True))
    completed = json.dumps({"type": "turn.completed", "usage": usage}, separators=(",", ":"))
    return f"{codex.ONE_TURN_STDOUT}\n{completed}"


def collection(lines: Iterable[str], invocation_stdout: str) -> request_coverage.RequestUsage:
    """What the collector reads of the invocation from the captured log with `lines` appended."""
    appended = codex.APPENDED
    facts = Invocation(capture.SESSION_ID, appended.resumed, appended.launched_at, appended.start)
    read = (*capture.log_lines(), *lines)
    session = request_codex.NativeSession(facts, enumerate(read))
    return request_codex.collect(invocation_stdout, session)
