# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many polling passes a run makes, and the drain it always ends with.

The polling body runs inside `scheduler_drained`, so the workers a pass
submitted are waited on even when the pass raised, and the drain sets the event
the shutdown watchdog is waiting on.

The recurring form fits artifact maintenance in at the END of the wait between
two passes: that is the quietest moment this loop has, where the short handlers
the last pass submitted have had the whole wait to finish. When it is owed
there, and the merge that ends the loop for a restart, are in
`docs/architecture.md#process-model` ("Artifact maintenance cadence",
"Self-restart guard").
"""
from __future__ import annotations

import contextlib
import logging
import time
from collections.abc import Iterator

from orchestrator import config
from orchestrator.agents import processes as _agent_processes
from orchestrator.runtime import artifact_schedule, artifacts, self_update, ticks
from orchestrator.runtime.options import PollingOptions
from orchestrator.runtime.startup import RepoClients
from orchestrator.runtime.state import RuntimeState
from orchestrator.scheduler.service import IssueScheduler

log = logging.getLogger("orchestrator")

_TICK_WAIT_STEP_SECONDS = 1


def wait_for_next_tick(state: RuntimeState) -> None:
    """Sleep interruptibly until the next configured polling interval."""
    for _ in range(config.POLL_INTERVAL):
        if not state.running:
            return
        time.sleep(_TICK_WAIT_STEP_SECONDS)


def run_polling_loop(
    state: RuntimeState,
    clients: RepoClients,
    scheduler: IssueScheduler,
) -> int | None:
    """Poll until signaled or a source checkout's self-modifying merge requests restart."""
    own_sha = self_update.own_head_sha()
    log.info("own HEAD=%s", own_sha)
    due_gate = artifact_schedule.DueGate()
    while state.running:
        if own_sha and self_update.self_modifying_merge_happened(own_sha):
            log.info(
                "self-modifying merge detected; exiting for restart",
            )
            return 0
        ticks.run_tick(state, clients, scheduler)
        wait_for_next_tick(state)
        artifacts.run_maintenance_when_due(state, clients, scheduler, due_gate)
    return None


def drive_polling(
    state: RuntimeState,
    options: PollingOptions,
    clients: RepoClients,
    scheduler: IssueScheduler,
) -> int | None:
    """Choose one-shot or recurring polling from parsed options."""
    if options.once:
        ticks.run_tick(state, clients, scheduler)
        return None
    return run_polling_loop(state, clients, scheduler)


def drain_scheduler(state: RuntimeState, scheduler: IssueScheduler) -> None:
    """Stop child groups when signaled, then wait for every worker."""
    if state.received_signal is not None:
        _agent_processes.terminate_all_running()
    scheduler.shutdown(wait=True)
    state.active_scheduler = None
    state.shutdown_complete.set()


@contextlib.contextmanager
def scheduler_drained(
    state: RuntimeState,
    scheduler: IssueScheduler,
) -> Iterator[None]:
    """Guarantee scheduler drain after the wrapped polling body."""
    try:
        yield
    finally:
        drain_scheduler(state, scheduler)
