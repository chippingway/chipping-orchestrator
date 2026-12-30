# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Submit family and fanout work with capacity rules and publication claims.

Family issues drain in order under active tracking. Fanout claims are
released after execution or refused submission, and an observed close that fans
out is submitted exempt from the caps. What the scheduler admits and refuses is
in `docs/configuration.md#parallel-processing` ("Parallel processing").
"""
from __future__ import annotations

import contextlib
import functools
import logging
from collections.abc import Callable

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.scheduler.models import SubmissionRequest
from orchestrator.scheduler.service import IssueScheduler
from orchestrator.workflow.engine import (
    dispatch_closure as _dispatch_closure,
    dispatch_workers as _dispatch_workers,
    poll_models as _poll_models,
    publication_holds as _publication_holds,
)

log = logging.getLogger("orchestrator.workflow")


# One line, so an operator grepping a tick's log sees the same shape whether
# the direct driver dispatched the issue on the caller's thread or the family
# bucket drained it; a fan-out task's failure is the scheduler's to log.
_PROCESSING_FAILED_LOG = "repo=%s issue=#%s processing failed"

_FAMILY_BUCKET_ISSUE: int = 0


def _drain_scheduler_family_bucket(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    scheduler: IssueScheduler,
    partition: _poll_models._PollablePartition,
) -> None:
    """Drain this tick's family-aware issues sequentially under one bucket.

    Runs as the single ``family=True`` scheduler submit per repo, so the
    family slot is held for the whole drain and this process runs no two
    family-aware handlers for the repo at once. ``scheduler.track_active``
    wraps each iteration because the base refresh and a later submit skip an
    issue by its own key, and the in-flight set would otherwise hold only the
    bucket's sentinel.

    An iteration whose claim the scheduler refuses is skipped, its issue left to
    a later polling pass, and the drain goes on. Per-issue exception isolation
    lives inside the loop so one raising family handler does not abort the rest
    of the bucket.

    The issue's writer claim is taken inside the tracked
    iteration, so an issue another poller on this host holds costs that one
    iteration and the drain moves on to the next. Each carries the poll's
    reading, and a capacity-exempt bucket's admits it to a dependency walk alone.
    """
    exempt = _poll_models._family_bucket_cap_exempt(partition.family_labels)
    for issue_number in partition.family_numbers:
        try:
            with scheduler.track_active(spec.slug, issue_number) as claimed:
                if not claimed:
                    log.info(
                        "repo=%s issue=#%s already in flight; "
                        "family bucket skipping this iteration",
                        spec.slug, issue_number,
                    )
                    continue
                _dispatch_workers._fanout_task(
                    gh, spec, issue_number, reading=partition.reading(issue_number, exempt=exempt),
                )()
        except Exception:
            log.exception(
                _PROCESSING_FAILED_LOG,
                spec.slug, issue_number,
            )


def _scheduler_per_repo_cap(spec: _config_models.RepoSpec) -> int:
    return max(1, int(getattr(spec, "parallel_limit", 1) or 1))


def _submit_scheduler_family_bucket(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    scheduler: IssueScheduler,
    partition: _poll_models._PollablePartition,
    per_repo_cap: int,
) -> None:
    family_numbers = partition.family_numbers
    if not family_numbers:
        return

    submitted = scheduler.submit(SubmissionRequest(
        spec.slug,
        _FAMILY_BUCKET_ISSUE,
        functools.partial(
            _drain_scheduler_family_bucket, gh, spec, scheduler, partition,
        ),
        family=True,
        cap_exempt=_poll_models._family_bucket_cap_exempt(partition.family_labels),
        per_repo_cap=per_repo_cap,
    ))
    if submitted:
        return

    # Where a gate refused it, `submit` logs the precise skip reason, at debug for
    # a previous tick's bucket still running (`duplicate_active`); this line
    # gives the dispatch-layer context -- how many issues were waiting on this
    # bucket -- so an operator can correlate "umbrella not advancing" with it.
    # A closed reading one of them carried was handled by the partition, so
    # one still owed is found by the next polling pass.
    log.info(
        "repo=%s family bucket (%d issues) not submitted this "
        "tick; next polling pass retries",
        spec.slug, len(family_numbers),
    )


def _submit_scheduler_fanout_issues(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    scheduler: IssueScheduler,
    partition: _poll_models._PollablePartition,
    per_repo_cap: int,
) -> None:
    for issue_number in partition.fanout_numbers:
        # Held from the submit rather than from the worker's first read, so a
        # close polled in that gap is not dropped. Given back by the task, or
        # below if the submit was refused and no task will run.
        _publication_holds.claim_publication(spec.slug, issue_number)
        submitted = scheduler.submit(SubmissionRequest(
            spec.slug,
            issue_number,
            _released_after(spec, issue_number, _dispatch_workers._fanout_task(
                gh, spec, issue_number, reading=partition.reading(issue_number),
            )),
            family=False,
            cap_exempt=(issue_number in partition.fanout_closed),
            per_repo_cap=per_repo_cap,
        ))
        if submitted:
            continue
        _publication_holds.release_publication(spec.slug, issue_number)
        _dispatch_closure._refused_submit(gh, spec, issue_number, partition.reading(issue_number))


def _released_after(
    spec: _config_models.RepoSpec, issue_number: int, task: Callable[[], None],
) -> Callable[[], None]:
    """The submitted task with the claim's own hold given back behind it."""
    return functools.partial(_releases_the_claim, spec.slug, issue_number, task)


def _releases_the_claim(
    repo_slug: str, issue_number: int, task: Callable[[], None],
) -> None:
    """Run one submitted task, and give the claim's hold back after it.

    Registered before the task runs rather than called after it, so a pass
    that raises gives the hold back too.
    """
    with contextlib.ExitStack() as given_back:
        given_back.callback(
            _publication_holds.release_publication, repo_slug, issue_number,
        )
        task()
