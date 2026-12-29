# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""When this process reclaims the artifacts of the issues it has finished.

The pass itself belongs to `git/worktrees/`: which issues a host still holds
something for, whether each has really ended, and the commit-pinned teardown
that spends one of those readings. This owner decides only whether that pass
may run now and what it is allowed to see while it does; how often a polling
run owes itself one is `artifact_schedule`'s.

Where the pass sits between polling passes, the scheduler barrier and the host
hold it runs under, and why they nest in that order are in
`docs/architecture.md#process-model` ("Artifact maintenance cadence", "The
order between them"). `docs/configuration.md#parallel-processing` has what the
barrier cannot answer for.
"""
from __future__ import annotations

import collections
import logging
import time

from orchestrator import config
from orchestrator.git.worktrees import discovery, maintenance
from orchestrator.git.worktrees.candidates import MaintenanceCandidate
from orchestrator.git.worktrees.maintenance_results import MaintenanceOutcome, MaintenanceResult
from orchestrator.runtime import artifact_records, artifact_schedule
from orchestrator.runtime.startup import RepoClients
from orchestrator.runtime.state import RuntimeState
from orchestrator.scheduler.service import IssueScheduler

# The channel is the worktree-lifecycle one the pass under this owner reports
# on, rather than the polling process's own: why a pass did not run is a fact
# about the artifacts.
log = logging.getLogger("orchestrator.worktree_lifecycle")

# How long the barrier may wait for the work already admitted to drain before
# the pass is given up on for this turn. Every second of it is a second in
# which no new issue may be admitted. What it is sized for is a handler already
# on its way out -- a label write mid-flight, a GitHub call being retried --
# and not an agent run: work still in flight when it expires defers the pass.
_QUIESCENCE_TIMEOUT_SECONDS = 30.0

# How long one pass may go on spending candidates before it gives this host
# back: the bound a polling process waiting for the host without a deadline
# relies on (`docs/architecture.md#process-model`, "Which side waits"). Sized
# for a pass over a host holding a handful of finished issues, and generous
# about each one: a candidate is a few local git commands, a few GitHub reads,
# and a remote listing.
#
# The clock starts when the pass starts working, so the one host scan in front
# of the candidates spends it too, and the barrier's own wait does not.
_HOST_HOLD_BUDGET_SECONDS = 120.0

_DEFERRED_LOG = (
    "artifact maintenance deferred: this host could not be proved quiet "
    "within %.0fs, so nothing was touched"
)

_UNCLAIMED_LOG = (
    "artifact maintenance deferred: this host is not this process's to take"
)

_CONTENDED_LOG = (
    "artifact maintenance deferred: another orchestrator process took this "
    "host while this one was going quiet"
)

_OVERRAN_LOG = (
    "artifact maintenance has held this host for %.0fs; giving it back with "
    "the rest of the candidates owed to the next pass"
)


class _Continuing:
    """Whether this pass may still act, asked at repository and candidate boundaries.

    No once the run's own stop flag is down, once the scheduler the granted
    hold rested on has closed, or once this pass has spent its share of the
    host, counted from when this was built.
    """

    def __init__(
        self, state: RuntimeState, scheduler: IssueScheduler,
    ) -> None:
        self._state = state
        self._scheduler = scheduler
        self._started = time.monotonic()

    def __call__(self) -> bool:
        if not self._state.running or self._scheduler.is_closed():
            return False
        held_for = time.monotonic() - self._started
        if held_for < _HOST_HOLD_BUDGET_SECONDS:
            return True
        log.info(_OVERRAN_LOG, held_for)
        return False


def _grouped_candidates(
    clients: RepoClients,
) -> dict[config.RepoSpec, list[MaintenanceCandidate]]:
    """Discover the candidates of this pass, split by the repository each is of.

    A repository the discovery will not answer for is named on the log and
    has no candidate here.
    """
    scan = discovery._maintenance_candidates(
        [spec for spec, _client in clients],
    )
    if scan.refused:
        log.info(
            "artifact maintenance will not answer for %s this pass",
            ", ".join(scan.refused),
        )
    grouped: dict[config.RepoSpec, list[MaintenanceCandidate]] = (
        collections.defaultdict(list)
    )
    for candidate in scan.candidates:
        grouped[candidate.artifacts.spec].append(candidate)
    return grouped


def _maintained(
    state: RuntimeState,
    clients: RepoClients,
    scheduler: IssueScheduler,
) -> tuple[MaintenanceResult, ...]:
    """Run the pass one repository at a time, and answer for each candidate it decided."""
    going = _Continuing(state, scheduler)
    grouped = _grouped_candidates(clients)
    answers: list[MaintenanceResult] = []
    for spec, github_client in clients:
        if not going():
            log.info(
                "artifact maintenance stopping before repo=%s: shutdown requested",
                spec.slug,
            )
            break
        answers.extend(maintenance._maintained_candidates(
            github_client,
            grouped.get(spec, ()),
            claimed=scheduler.is_active,
            going=going,
        ))
    return tuple(answers)


def _log_answers(answers: tuple[MaintenanceResult, ...]) -> None:
    """Report every candidate the pass decided about, and the tally over them.

    One line per candidate, retained ones included: a candidate this pass keeps
    for the same reason every time is the one an operator has to settle by
    hand, and it is invisible in a count.
    """
    if not answers:
        log.info("artifact maintenance found no candidate to consider")
        return
    counted = collections.Counter(answer.outcome for answer in answers)
    for answer in answers:
        reported = answer.candidate.artifacts
        about = f" ({answer.subject})" if answer.subject else ""
        log.info(
            "issue=#%d repo=%s artifacts %s: %s%s",
            reported.issue_number, reported.spec.slug,
            answer.outcome, answer.reason, about,
        )
    log.info(
        "artifact maintenance over %d candidate(s): "
        "cleaned=%d retained=%d failed=%d",
        len(answers),
        counted[MaintenanceOutcome.CLEANED],
        counted[MaintenanceOutcome.RETAINED],
        counted[MaintenanceOutcome.FAILED],
    )


def run_maintenance_pass(
    state: RuntimeState,
    clients: RepoClients,
    scheduler: IssueScheduler,
    *,
    gate: artifact_schedule.DueGate | None = None,
) -> None:
    """Run one maintenance pass over the configured repositories, which `_Continuing` may end early.

    Nothing is scanned or reclaimed unless this run has clients, is still going
    and holds a claim on the host when asked, went quiet behind the barrier,
    and holds the host exclusively. Why a polling run takes that hold inside
    the barrier is in `docs/architecture.md#process-model` ("The order between
    them").

    Where a `gate` is given, it must also admit the pass, asked inside both.

    Total boundary. A pass is tidiness running beside the work, so a discovery
    that raised, a client that would not answer, or a teardown step nothing
    caught must cost the polling loop around it nothing beyond this line.
    """
    if not clients or not state.running:
        return
    if not state.host_claim.taken:
        log.info(_UNCLAIMED_LOG)
        return
    try:
        with scheduler.maintenance_barrier(
            timeout=_QUIESCENCE_TIMEOUT_SECONDS,
        ) as quiet:
            if not quiet:
                log.info(_DEFERRED_LOG, _QUIESCENCE_TIMEOUT_SECONDS)
                return
            with state.host_claim.exclusive() as sole:
                if not sole:
                    log.info(_CONTENDED_LOG)
                    return
                if gate is not None and not gate.admitted():
                    return
                answers = _maintained(state, clients, scheduler)
                _log_answers(answers)
                artifact_records.record_cleanup_results(answers)
    except Exception:
        log.exception("artifact maintenance raised; nothing further was taken")


def run_maintenance_when_due(
    state: RuntimeState,
    clients: RepoClients,
    scheduler: IssueScheduler,
    gate: artifact_schedule.DueGate,
) -> None:
    """Run a pass where the gate says one is owed and no stop has reached this run."""
    if state.running and gate.due():
        run_maintenance_pass(state, clients, scheduler, gate=gate)
        gate.settle()
