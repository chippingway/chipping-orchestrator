# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Drive a sequential poll or submit its partition through the issue scheduler.

Poll-time closure evidence determines which processing scope to enter, and the
sequential entry takes the issue's writer claim before any of them and reads
the issue again under it. Refetched issues preserve observed closes, and
scheduled work includes cleanup that a prior pass left owed outside the
current poll results. What each dispatch path reads, holds, and skips is in
`docs/state-machine.md#per-tick-flow-workflowengineticktick`.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.issues import issue_is_closed
from orchestrator.scheduler.service import IssueScheduler
from orchestrator.workflow.engine import (
    cleanup_observation as _cleanup_observation,
    dispatch_partition as _dispatch_partition,
    dispatch_workers as _dispatch_workers,
    issue_processing as _issue_processing,
    observations,
    poll_models as _poll_models,
    poll_reading as _poll_reading,
    scheduled_dispatch as _scheduled_dispatch,
)

log = logging.getLogger("orchestrator.workflow")


def _process_polled_issue(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, *, read_at: int,
) -> None:
    """Dispatch one issue this thread polled and still holds.

    `read_at` is the moment the loop read before it listed anything
    (`claim_notes.moment`), so no later than the read `issue` is.

    An issue its classification skips is dropped unless this poll read it
    closed or a close is already latched for it. A latched close, or a closed
    reading on a cleanup label, goes to the sweep.
    """
    latched = observations.close_observed(spec.slug, int(issue.number))
    closed = issue_is_closed(issue)
    skip, label = _poll_reading._classify_pollable_issue(gh, spec, issue)
    if skip and not (latched or closed):
        return
    _claimed_poll(
        gh, spec, issue,
        _poll_models._PollReading(closed=closed, read_at=read_at),
        cleanup=latched or (closed and label in _poll_models._CLEANUP_ROUTE_LABELS),
    )


def _claimed_poll(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    reading: _poll_models._PollReading,
    *,
    cleanup: bool,
) -> None:
    """Take one polled issue's writer claim, and pass it down the route it earned.

    The reading carries the moment the loop read before listing, not one read
    here: a hold another thread of this process found while this one
    classified the issue would otherwise read as one the close was read after.
    """
    issue_number = int(issue.number)
    with _issue_processing._writer_claim(
        gh, spec, issue_number, closed=issue if reading.closed else None,
    ) as held:
        if not held:
            return
        if cleanup:
            _claimed_cleanup(gh, spec, issue_number, reading)
            return
        _dispatch_workers._polled_refetch(gh, spec, issue_number, reading=reading)


def _claimed_cleanup(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    reading: _poll_models._PollReading,
) -> None:
    """Sweep one polled issue whose writer claim this thread holds.

    A closed reading is latched first, fresh and with its moment, as the
    enumeration latches its own on the worker paths; the refetch is inside
    the hold, so one that raises keeps the reading.
    """
    if reading.closed:
        observations.observe_close(spec.slug, issue_number, reading.read_at, fresh=True)
    with _cleanup_observation._cleanup_observation(gh, spec, issue_number):
        _issue_processing._process_issue(
            gh, spec, gh.get_issue(issue_number),
            reading=_poll_models._PollReading(cleanup_only=True, closed=True),
        )


def _dispatch_via_scheduler(
    gh: GitHubClient, spec: _config_models.RepoSpec, scheduler: IssueScheduler,
) -> None:
    """Partition this tick's issues and hand them to the scheduler: the family bucket, then the fan-out.

    Which issue goes to which is the partition's to decide
    (`poll_models._PollablePartitionBuilder`), and how each is submitted and
    drained is `scheduled_dispatch`'s.

    Completion reaping is the polling loop's job, not this function's. Why the
    family work is one bucket is in
    `docs/architecture.md#per-tick-flow-workflowengineticktick`, and which
    submits the caps exempt in
    `docs/state-machine.md#per-tick-flow-workflowengineticktick`.
    """
    per_repo_cap = _scheduled_dispatch._scheduler_per_repo_cap(spec)
    partition = _dispatch_partition._partition_pollable_issues(
        gh, spec, observations.observed_closes(spec.slug),
    )

    _scheduled_dispatch._submit_scheduler_family_bucket(gh, spec, scheduler, partition, per_repo_cap)
    _scheduled_dispatch._submit_scheduler_fanout_issues(gh, spec, scheduler, partition, per_repo_cap)
