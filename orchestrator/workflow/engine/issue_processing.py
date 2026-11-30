# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Route one issue through cleanup or guarded stage dispatch and record evaluation timing.

Every dispatch seam enters an issue under its host-local writer claim, keyed
on the repository's numeric id and taken before the refetch and the close
recovery wrapped around this processing, and a contender skips the issue
whole, keeping only a closed reading in this process's latch, tied to the
cycle it ends only where a read proves it. The record the guards decide on
is read under that claim, so the poll's classification admits nothing: a
record admission refuses stops the pass before any guard, reconciliation,
or handler acts, and a handler whose own reading a later edit left refused
is abandoned where it read it. The publication claim surrounds the handler,
and evaluation analytics run on both success and failure.
Hard-skip controls preserve their observed close exception before that
processing begins.
"""
from __future__ import annotations

import contextlib
import logging
import time
from collections.abc import Iterator

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github import client as _client, pinned_refusal as _pinned_refusal
from orchestrator.observability.analytics.recording import events as _recording_events
from orchestrator.scheduler import writer_claims as _writer_claims
from orchestrator.workflow.engine import (
    contended_closes as _contended_closes,
    dispatch_guards as _dispatch_guards,
    poll_models as _poll_models,
    poll_reading as _poll_reading,
    publication_holds as _publication_holds,
    stage_targets as _stage_targets,
)
from orchestrator.workflow.state import WorkflowLabel, stage_name

log = logging.getLogger("orchestrator.workflow")


_TERMINAL_LABELS = (WorkflowLabel.DONE, WorkflowLabel.REJECTED)


@contextlib.contextmanager
def _writer_claim(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    *,
    closed: Issue | None = None,
    alongside: bool = False,
) -> Iterator[bool]:
    """Hold this issue's writer claim across one whole dispatch, or refuse it.

    Taken where each dispatch seam starts rather than around `_process_issue`:
    what the seam wraps around this processing -- the refetch, the close a
    refetch establishes, a sweep's cleanup observation, an ordinary pass's
    closed reading -- reads the record and writes receipts on the strength of
    it, so it is as much a writer as the handler is. The poll's own receipt
    is taken under it too, `alongside` whatever worker of this process holds
    the issue.

    Keyed on the client's `repo_id`, never a name: `spec.slug` is an
    operator's spelling and `repo_slug` the name GitHub answered at fetch, so
    pollers started either side of a rename would each hold "the" claim on a
    file of its own.

    A refusal writes nothing for the issue -- no refetch, guard, recovery,
    handler, receipt, or evaluation record -- and leaves whatever this process
    held for it as it was, so the next polling pass tries again. `closed` is
    the issue as the poll read it, where that reading was CLOSED: a refusal
    keeps it in this process's latch, the one place a contender may write,
    scoped to a cycle only where a read proves it (`contended_closes`).
    """
    with _writer_claims.issue_writer(
        gh.repo_id, issue_number, alongside=alongside, repo_name=spec.slug,
    ) as held:
        if not held and closed is not None:
            _contended_closes._kept_contended_close(gh, spec, closed)
        yield held


def _route_issue_to_handler(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    label: str | None,
    *,
    reading: _poll_models._PollReading = _poll_models._POLLED_OPEN,
) -> None:
    """Dispatch one issue to its stage handler by workflow label.

    The module the table names is imported at call time and the handler read
    off it as an attribute, so the patch that intercepts a dispatch is the one
    against that module -- the stage's own handler owner.
    ``done`` / ``rejected`` are terminal no-ops; an unrecognized label is
    logged and left alone for a human. Timing and the ``stage_evaluation``
    analytics record stay in ``_process_issue``, which wraps this call in its
    try / except / finally.

    Two routes are taken ahead of the table. A closed issue on a cleanup-swept
    label goes to the sweep owner, because its label names a handler that would
    resume the workflow its close ended. And what the issue's own pinned
    comment records can stop the tick outright -- a record admission refuses,
    which stops it with nothing written, a restart an operator has
    authorized over a settled cancellation, a live adjudication the label was
    moved out from under, a snapshot this child was cut from and the remote no
    longer has, a cancelled cycle this owner has still to settle, or an
    unlabeled issue this orchestrator has already greeted once. The
    cleanup route comes first: that guard spends a pinned read to decide, and a
    closed owner is not dispatched on any of those answers.

    ``cleanup_only`` is that first route arriving as a decision rather than as
    a reading. It is set by the submit that a closed cleanup owner was
    classified into, and it BINDS: the worker refetches the issue after the
    classification, so a human who reopens one in that window would otherwise
    have the freshly-read label send it to the handler its cap-exempt submit
    was granted on the understanding it would never reach. What the sweep does
    with an issue that is open again is mark the cancellation the observed
    close already earned and stop there, leaving every external part of the
    ending to the guard that owns a reopened cancelled owner from the next
    tick.

    A control label the closed reading was let past is re-applied BEHIND the
    guard, because what that reading buys is the mark and nothing else: the
    park was waived so an observed close could be recorded before it was lost,
    and a record with no late cycle to mark has nothing to record -- so the
    stage handler below it would be the one reaction an operator's `paused`
    exists to prevent.

    A pass runs only the stage its admission covered: a label its refetch
    reads outside the lane it was admitted to (`_PollReading.lane`) is left to
    the next poll ahead of the guards, and so is a closed reading's issue that
    reads open again, behind the guard that applies the close to a live cycle.

    The handler reads the pinned comment again as it starts, through
    `record_admission.admitted_state`, and a human can have edited it since the
    guards read it. A reading admission refuses there raises `RecordRefused`,
    caught here, so the handler is abandoned with nothing past that read done
    and the pass ends as an ordinary one: the refusal is said, and the next
    tick's guards refuse the issue again.
    """
    if reading.cleanup_only or _poll_reading._cleanup_sweep_only(issue, label):
        _stage_targets._call_handler(gh, spec, issue, _stage_targets._CLEANUP_SWEEP_TARGET)
        return
    if _poll_reading._outside_its_lane(issue, label, reading):
        log.info(
            "repo=%s issue=#%s reads %s now, a stage its admission does not "
            "cover; leaving it to the next poll's admission",
            spec.slug, issue.number, label,
        )
        return
    try:
        held = _dispatch_guards._pinned_state_refuses(gh, spec, issue, label, reading=reading)
    except _pinned_refusal.PinnedWriteChanged:
        held = True
    if held:
        return
    if _poll_reading._reopened_since_polled(issue, reading):
        log.info(
            "repo=%s issue=#%s was read closed by the poll and is open again; "
            "leaving its %s stage to the next poll's ordinary admission",
            spec.slug, issue.number, label,
        )
        return
    if _dispatch_guards._parked_past_the_mark(spec, issue):
        return
    target = _stage_targets._STAGE_HANDLER_TARGETS.get(label)
    if target is not None:
        # A handler that meets a record admission refuses -- a human edited the
        # comment since the guards read it -- is abandoned where it met it: at
        # its own reading, or at a write the writer refused over that record.
        with contextlib.suppress(_pinned_refusal.RecordRefused):
            _stage_targets._call_handler(gh, spec, issue, target)
    elif label not in _TERMINAL_LABELS:
        log.warning(
            "repo=%s issue=#%s label=%r not implemented yet; leaving alone",
            spec.slug, issue.number, label,
        )


def _process_issue(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    *,
    reading: _poll_models._PollReading = _poll_models._POLLED_OPEN,
) -> None:
    # Postponed-task hold: applying `backlog` (or `paused`) parks the issue
    # outside the state machine entirely until the label is removed, so the
    # orchestrator never decomposes, spawns an agent, or otherwise reacts
    # while the operator is using the label as a "not yet" signal. Hard-skips
    # are NOT counted as a stage evaluation: no handler runs and there is
    # nothing to time.
    label = gh.workflow_label(issue)
    if _poll_reading._hard_skipped(spec, issue, label, reading):
        return
    log.info("repo=%s issue=#%s label=%r", spec.slug, issue.number, label)
    # Time the handler dispatch and append a single `stage_evaluation`
    # analytics record on exit. `evaluation_result` flips to "error" inside the
    # except clause so an unhandled exception still produces a timing
    # record before propagating -- the tick loop's per-issue try/except
    # already logs and isolates the failure, so re-raising here keeps
    # the existing dispatch / exception contract intact. The append
    # itself is internally hardened against OSError; an analytics
    # misconfiguration cannot stop the per-issue tick from advancing.
    start = time.monotonic()
    evaluation_result = "ok"
    try:
        # Advertised for the whole dispatch, so a close another thread
        # observes while this one is acting is not dropped again out from
        # under the barriers that read it. Those barriers stand immediately
        # before a push and the publications they guard carry no late cycle,
        # which is the one thing a poll drops a reading on. The drop is
        # postponed rather than refused: `observations` takes it again as the
        # window closes.
        with _publication_holds.publishing(spec.slug, issue.number):
            _route_issue_to_handler(gh, spec, issue, label, reading=reading)
    except Exception:
        evaluation_result = "error"
        raise
    finally:
        duration_s = round(time.monotonic() - start, 3)
        _recording_events.record_stage_evaluation(
            repo=getattr(gh, "_repo_slug", None) or "",
            issue=issue.number,
            stage=stage_name(label),
            duration_s=duration_s,
            result=evaluation_result,
        )
