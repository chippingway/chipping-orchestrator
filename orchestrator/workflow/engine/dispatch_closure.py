# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Keep poll and refetch close readings across processing and refused submissions.

The shared observation registry retains a close until it is settled.
Receipt recording is its stage owner's, and a refused worker
submission leaves the obligation as the enumeration's own reconciliation left
it, save that a cleanup's receipt is tried again. A close on an issue whose
pinned record admission refuses is retained with nothing written for it, since
that record says neither what a receipt would name nor that nothing is owed.

Why a reading is latched before anything can fail, and why its receipt is a
comment, are in `docs/state-machine.md#stage-handlers` ("Closed-owner cleanup
sweep").
"""
from __future__ import annotations

import contextlib
import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.issues import (
    issue_is_closed,
)
from orchestrator.scheduler import claim_notes as _claim_notes
from orchestrator.workflow.engine import (
    issue_processing as _issue_processing,
    observations,
    poll_models as _poll_models,
)
from orchestrator.workflow.stages.decomposition import late_close_observation as _late_close_observation

log = logging.getLogger("orchestrator.workflow")


# Why a held observation went unspent, as `_said_deferred` logs it; the
# reasons of a cleanup pass that ran are `cleanup_observation`'s.
_HELD_BY_A_WORKER = "a worker is already running it"


def _recorded_at_poll(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    read_at: int | None,
) -> bool:
    """Latch this closed reading and try to get its durable half written.

    Latched FIRST, because the reading is the one thing this exists to keep
    and everything after it is a request that can fail. Dropped again only
    where the record positively says there is nothing to end -- such an issue
    is owed a turn, not an observation, and carrying one would send it through
    a cleanup pass it never earned. A record admission refuses never says that,
    and is kept with nothing posted for it. `read_at` is the moment the latch
    is given, as a `fresh` reading; without one this is an owed reading
    retried, which withdraws nothing.

    Answers whether the reading was kept.
    """
    issue_number = int(issue.number)
    observations.observe_close(spec.slug, issue_number, read_at, fresh=read_at is not None)
    if _late_close_observation._record_observed_close(
        gh, spec, issue_number, polled=issue,
    ):
        return True
    observations.settle_close(spec.slug, issue_number)
    return False


@contextlib.contextmanager
def _refetched_close(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    reading: _poll_models._PollReading,
):
    """Hold a close the REFETCH established and the enumeration could not.

    Taken before anything acts on it, as the enumeration takes its own, and
    held across the pass where `_recorded_at_poll` kept it. A pass already
    carrying a closed reading holds nothing here, the poll having taken that
    one.

    The moment it is latched at is read after the refetch, which is sound
    only because the refetch was taken under this pass's claim: every other
    poller's hold this process can find had ended before the claim was
    granted, so none falls between the read and the moment.
    """
    if reading.closed or not issue_is_closed(issue):
        yield
        return
    read_at = _claim_notes.moment()
    if not _recorded_at_poll(gh, spec, issue, read_at):
        yield
        return
    with _closed_reading(gh, spec, int(issue.number), read_at):
        yield


def _refused_submit(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    reading: _poll_models._PollReading,
) -> None:
    """Hold whatever observation a refused fan-out submit was carrying, as the enumeration left it.

    What the enumeration reconciled under the issue's claim just before stands:
    a worker still running the issue may restart the cycle, so a reading revived
    or re-bound here could end a cycle started after it. Only a cleanup still
    held -- maybe an owed close never yielded -- has its receipt tried again,
    where the claim is granted alongside any such worker, and with no moment.
    """
    if not observations.close_observed(spec.slug, issue_number):
        return
    if not reading.cleanup_only:
        if reading.closed:
            _said_deferred(spec, issue_number, _HELD_BY_A_WORKER)
        return
    with _issue_processing._writer_claim(
        gh, spec, issue_number, alongside=True,
    ) as held:
        if held:
            _deferred_cleanup(gh, spec, issue_number, _HELD_BY_A_WORKER)


@contextlib.contextmanager
def _closed_reading(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    read_at: int | None = None,
):
    """Hold one closed issue's reading across the pass that would spend it.

    Asked on the way out however the pass ends, since a pass that returned may
    not have spent the reading (`docs/state-machine.md#stage-handlers`, the
    closed-owner cleanup sweep). What a pass that DID mark it leaves behind is
    a record positively saying there is nothing to end, which drops the reading
    again. `read_at` is the moment the reading was taken at, where its taker
    knew one.
    """
    try:
        yield
    finally:
        _kept_closed_reading(gh, spec, issue_number, read_at)


def _kept_closed_reading(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    read_at: int | None = None,
) -> None:
    """Hold a closed reading no pass acted on, unless the record says not to.

    Latched before the record is asked, since that read can fail and a reading
    dropped costs the close itself, and `fresh`, so a drop postponed before
    does not outlive a decision to keep it.
    """
    observations.observe_close(spec.slug, issue_number, read_at, fresh=True)
    if not _late_close_observation._record_observed_close(gh, spec, issue_number):
        observations.settle_close(spec.slug, issue_number)
        return
    _said_deferred(spec, issue_number, _HELD_BY_A_WORKER)


def _deferred_cleanup(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    reason: str,
) -> None:
    """Latch a close no pass settled, log why, and try to get its receipt written.

    It hands back an owed reading, so it latches no moment and withdraws no
    drop a publication hold postponed.
    """
    observations.observe_close(spec.slug, issue_number)
    _said_deferred(spec, issue_number, reason)
    _late_close_observation._record_observed_close(gh, spec, issue_number)


def _said_deferred(
    spec: _config_models.RepoSpec, issue_number: int, reason: str,
) -> None:
    """Say what was held, so an operator can tell one hold from the other."""
    log.info(
        "repo=%s issue=#%d observed closed with a late cycle to settle, but "
        "%s; holding the observation and sweeping it on the next polling "
        "pass",
        spec.slug, issue_number, reason,
    )
