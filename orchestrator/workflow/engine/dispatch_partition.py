# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Partition fresh poll results together with cleanup the observation registry still owes.

A close this poll read, or one still owed on an issue it lists, is reconciled
with the issue's record where its writer claim is granted, before its work is
submitted, and an issue missing from the poll response is scheduled while a
close held on it is unsettled. Why is in `docs/state-machine.md#stage-handlers`
("Closed-owner cleanup sweep").
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.issues import (
    issue_is_closed,
)
from orchestrator.scheduler import claim_notes as _claim_notes
from orchestrator.workflow.engine import (
    dispatch_closure as _dispatch_closure,
    issue_processing as _issue_processing,
    poll_models as _poll_models,
    poll_reading as _poll_reading,
)


def _partition_pollable_issues(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    deferred: frozenset[int] | None = None,
) -> _poll_models._PollablePartition:
    """Split this tick's pollable issues into the family and fanout buckets.

    Hard-skipped issues, and dependency walks not due this tick, are dropped
    save where a close was read or is still held. An issue in `deferred` -- the
    closes this process still holds -- is routed to its cleanup whatever this
    poll reads of it, and is added where the enumeration does not yield it at
    all.

    The moment every closed reading here carries is read before the listing
    asks GitHub for anything, so it is no later than any read the listing
    takes: another poller's hold that ended before it ended before the issue
    was read, and one that did not may have written the record since.
    """
    builder = _poll_models._PollablePartitionBuilder(
        deferred=deferred or frozenset(), read_at=_claim_notes.moment(),
    )
    for issue in gh.list_pollable_issues():
        _sorted_pollable(builder, gh, spec, issue)
    builder.add_unyielded()
    return builder.build()


def _sorted_pollable(
    builder: _poll_models._PollablePartitionBuilder,
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
) -> None:
    """Classify one yielded issue into the bucket its route names.

    A skipped issue is dropped unless this poll read it closed or an earlier
    close is still owed. Either goes to `_recorded_at_poll` here, ahead of any
    submit, under the issue's writer claim, `alongside` a worker of this
    process still running the issue; a refused claim leaves a closed reading to
    `contended_closes`. Under the claim, a close this poll read is latched at
    the moment read before the listing, which the partition's reading of it
    carries too; an owed issue read open is latched with no moment, its close
    being an earlier one, and is retried rather than read afresh.
    """
    issue_number = int(issue.number)
    closed = issue_is_closed(issue)
    skip, label = _poll_reading._classify_pollable_issue(gh, spec, issue)
    if skip and not (closed or builder.owed(issue_number)):
        return
    builder.add(issue_number, label, closed)
    if not (closed or builder.owed(issue_number)):
        return
    with _issue_processing._writer_claim(
        gh, spec, issue_number, closed=issue if closed else None, alongside=True,
    ) as held:
        if held:
            _dispatch_closure._recorded_at_poll(gh, spec, issue, builder.read_at if closed else None)
