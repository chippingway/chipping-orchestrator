# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Refetch and process ordinary and cleanup work under the appropriate close scope.

Each worker entry takes the issue's writer claim before anything else, so its
refetch and observation scopes run under it and a contender leaves every
reading, a latched close included, as it found it for the next poll; the
sequential loop's pass refetches under the claim its own entry took. What a
pass is held to under the claim is in
`docs/state-machine.md#per-tick-flow-workflowengineticktick` ("Per-tick flow").
Each worker pass mints its own GitHub client. Closed readings and cleanup
passes finish through their observation contexts so a race or failed pass does
not discard the owed ending.
"""
from __future__ import annotations

import contextlib
import functools
from collections.abc import Callable

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.workflow.engine import (
    cleanup_observation as _cleanup_observation,
    dispatch_closure as _dispatch_closure,
    issue_processing as _issue_processing,
    observations,
    poll_models as _poll_models,
)


def _polled_refetch(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    *,
    reading: _poll_models._PollReading,
) -> None:
    """Read one polled issue again under its writer claim, and dispatch that.

    An ordinary stage dispatch chooses its handler by the label this read
    returns, on the caller's own client, since nothing here crosses a thread.

    A CLOSED reading is held across the whole pass, refetch included.
    """
    held = (
        _dispatch_closure._closed_reading(gh, spec, issue_number, reading.read_at)
        if reading.closed else contextlib.nullcontext()
    )
    with held:
        refetched = gh.get_issue(issue_number)
        with _dispatch_closure._refetched_close(gh, spec, refetched, reading):
            _issue_processing._process_issue(gh, spec, refetched, reading=reading)


def _refetch_and_process(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    *,
    reading: _poll_models._PollReading = _poll_models._POLLED_OPEN,
) -> None:
    """Mint a per-worker client, refetch the Issue, and run its handler.

    An issue crosses the thread boundary as its NUMBER. PyGithub's ``Issue`` and
    the parent ``GitHubClient`` / ``Repository`` / ``Requester`` chain hold
    mutable per-request state that is not documented thread-safe, so each
    worker calls ``gh._for_worker_thread()`` to mint a fresh client, refetches
    its Issue against THAT client, and hands both to the handler. The holds a
    closed or cleanup pass wraps around that refetch still ask through ``gh``.

    An ordinary pass that finds a close latched once it holds the claim --
    one a poll took after this pass was queued -- runs as that close's cleanup
    instead, the route the partition gives an owed issue: the sweep ties the
    close to the cycle the record names or settles it, where barriers on a
    stage handler's road could read it unscoped.
    """
    with _issue_processing._writer_claim(gh, spec, issue_number) as held:
        if not held:
            return
        if not (reading.closed or reading.cleanup_only) and observations.close_observed(spec.slug, issue_number):
            _swept_pass(gh, spec, issue_number)
            return
        _refetched_pass(gh, spec, issue_number, reading=reading)


def _refetched_pass(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    *,
    reading: _poll_models._PollReading,
) -> None:
    """The refetch and dispatch a worker runs once it holds the issue.

    Apart from its claim because the closed and cleanup passes take that claim
    outside the observation scope they wrap this in, and a second claim on the
    same issue would be refused by the first.
    """
    worker_gh = gh._for_worker_thread()
    worker_issue = worker_gh.get_issue(issue_number)
    with _dispatch_closure._refetched_close(worker_gh, spec, worker_issue, reading):
        _issue_processing._process_issue(worker_gh, spec, worker_issue, reading=reading)


def _fanout_task(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    *,
    reading: _poll_models._PollReading,
) -> Callable[[], None]:
    """The callable one fan-out submit hands the scheduler, and the pass a family drain runs per issue.

    What the poll read is bound into the callable rather than re-derived: a
    cleanup stays one after a reopen, and the label the refetch reads may not
    widen the lane the submit was admitted to.
    """
    if reading.cleanup_only:
        return functools.partial(_swept_for_cleanup, gh, spec, issue_number)
    if reading.closed:
        return functools.partial(
            _closed_ordinary_pass, gh, spec, issue_number, reading=reading,
        )
    return functools.partial(
        _refetch_and_process, gh, spec, issue_number, reading=reading,
    )


def _closed_ordinary_pass(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    *,
    reading: _poll_models._PollReading,
) -> None:
    """Run a closed issue's ordinary pass, inside the hold its reading is owed (`_closed_reading`).

    Held only where the enumeration kept a reading at all. It asked the same
    record already, and an issue it settled there is a closed one with no cycle
    left to end: asking again would spend a pinned read to reach the same answer,
    and re-latching in between would route an ordinary terminal through a
    cleanup pass on the tick after this one.
    """
    with _issue_processing._writer_claim(gh, spec, issue_number) as held:
        if not held:
            return
        if not observations.close_observed(spec.slug, issue_number):
            _refetched_pass(gh, spec, issue_number, reading=reading)
            return
        with _dispatch_closure._closed_reading(gh, spec, issue_number, reading.read_at):
            _refetched_pass(gh, spec, issue_number, reading=reading)


def _swept_for_cleanup(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
) -> None:
    """Run one issue's cleanup pass, under the issue's writer claim."""
    with _issue_processing._writer_claim(gh, spec, issue_number) as held:
        if held:
            _swept_pass(gh, spec, issue_number)


def _swept_pass(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
) -> None:
    """The cleanup a worker runs once it holds the issue, inside the hold its latch is owed."""
    with _cleanup_observation._cleanup_observation(gh, spec, issue_number):
        _refetched_pass(
            gh, spec, issue_number,
            reading=_poll_models._PollReading(cleanup_only=True, closed=True),
        )
