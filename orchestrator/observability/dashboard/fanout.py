# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How one page load's reads are issued, once the flag has said which way."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from orchestrator.observability.dashboard import read_mode

NamedReader = tuple[str, Callable[[], Any]]


def fan_out_reads(
    readers: Sequence[NamedReader],
    *,
    parallel: bool,
    max_workers: int = read_mode.PARALLEL_READS_MAX_WORKERS,
) -> dict[str, Any]:
    """Run one wave of readers and key each result by its reader's name.

    The parallel branch submits the wave in order and then waits on the futures in that same order, so a reader that
    raises surfaces as the caller's own exception from the same position the
    sequential branch would have stopped at.
    """
    if not parallel:
        return {name: reader() for name, reader in readers}
    # Reached only when an operator turned the fan-out on, so the default
    # install -- and every non-dashboard importer of this package -- never
    # builds a pool or pays for the machinery behind one.
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [(name, pool.submit(reader)) for name, reader in readers]
        return {name: future.result() for name, future in futures}
