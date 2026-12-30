# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Route one issue through cleanup or guarded stage dispatch and record evaluation timing.

Every dispatch seam enters an issue under this module's writer claim, taken
before the refetch and the close recovery wrapped around this processing, so
the record the guards decide on is read under it and the poll's classification
admits nothing. What the claim is keyed on, what a contender keeps, and what
admission stops are in
`docs/state-machine.md#per-tick-flow-workflowengineticktick`.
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

    A refusal runs no guard, recovery, or handler and writes nothing to the
    issue; the next polling pass tries again. `closed` is the issue as the
    poll read it, where that reading was CLOSED: a refusal hands it to
    `contended_closes`, which may keep it in this process's latch, the one
    place a contender may write. Without it whatever this process held for the
    issue is left as it was.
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

    ``done`` / ``rejected`` have no ordinary stage handler; any other workflow
    label the table pairs with none is logged and left alone for a human.

    The cleanup route is taken ahead of the guards, since they spend a pinned
    read to decide and a closed owner is not dispatched on any of their
    answers. ``cleanup_only`` is that route decided ahead of the refetch, and
    it BINDS over a refetch that reads the issue open again.

    A pass runs only the stage its admission covered: a label its refetch
    reads outside the lane it was admitted to (`_PollReading.lane`) is left to
    the next poll ahead of the guards, and so is a closed reading's issue that
    reads open again, behind the guard that applies the close to a live cycle.

    A stage handler that raises `RecordRefused`, over a refused record or branch,
    is abandoned there, and the pass ends as an ordinary one.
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
    if _dispatch_guards._pinned_state_refuses(
        gh, spec, issue, label, reading=reading,
    ):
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
        # A record can turn refused behind the guards' read -- a human edits the
        # comment -- so the handler is abandoned where the refusal was raised: at
        # its own reading, or at a whole-state write over that record.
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
    # A hard skip is not counted as a stage evaluation: no handler runs and
    # there is nothing to time.
    label = gh.workflow_label(issue)
    if _poll_reading._hard_skipped(spec, issue, label, reading):
        return
    log.info("repo=%s issue=#%s label=%r", spec.slug, issue.number, label)
    # `evaluation_result` flips to "error" inside the except clause, so an
    # unhandled exception still produces a timing record before propagating.
    start = time.monotonic()
    evaluation_result = "ok"
    try:
        # Advertised for the whole dispatch, so a close another thread
        # observes while this one is acting is not dropped again out from
        # under the barriers that read it (`publication_holds`).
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
            evaluation_result=evaluation_result,
        )
