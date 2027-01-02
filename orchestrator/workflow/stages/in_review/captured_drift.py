# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Finish a captured requirements-drift resume on `in_review` the recovery admitted, with no developer run.

It is finished by the live tick's own disposition (`drift._dispose_drift_result`),
run inside `captured_rereads.rereads`: the pull request fetched here and the
carry's reads of both surfaces are requests behind the admission's readings. What
is staged from the capture, what the carry crosses, and what holds the capture are
in `docs/state-machine.md#pinned-state` ("The captured-completion recovery").
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import captured_rereads as _rereads
from orchestrator.workflow.engine import (
    completion_recovery_models as _recovery_models,
    delivery_records as _delivery_records,
    drift_delivery as _drift_delivery,
)
from orchestrator.workflow.stages.implementing import captured_drift as _captured_drift
from orchestrator.workflow.stages.in_review import drift as _drift, models as _models, state as _state

log = logging.getLogger("orchestrator.workflow")

# The ends one delivered stretch is spelled as: the issue thread's comes
# first, and a pull request conversation's after it.
_ONE_STRETCH = 2


def recovers(admitted: _recovery_models.AdmittedCompletion) -> bool:
    """Finish the admitted capture through the stage's drift disposition, or hold it.

    Always True: the tick is the capture's.
    """
    context = _context(admitted)
    carried = None if context is None else _carried(context, admitted)
    if carried is None:
        return True
    rebuilt = _captured_drift.settled_resume(admitted)
    context.state.set(_state._HANDOFF_PENDING, True)
    run = admitted.capture.run
    with _rereads.rereads(admitted):
        _drift._dispose_drift_result(context, _models._DriftResume(
            worktree=Path(run.worktree),
            dev_result=rebuilt,
            paused=False,
            before_sha=run.before_sha,
            delivery=_captured_drift.frozen_reading(admitted),
            carried=carried,
        ))
    return True


def _context(admitted: _recovery_models.AdmittedCompletion) -> _models._InReviewContext | None:
    """The in_review tick's handles over the admitted reading, its pull request fetched; None where none read."""
    number = int(admitted.state.get(_pinned_keys.PR_NUMBER))
    try:
        pull_request = admitted.gh.get_pr(number)
    except Exception:  # noqa: BLE001 - a pull request nobody could fetch holds the capture, never invalidates it
        log.warning(
            "issue=#%d could not fetch the pull request its captured drift resume is finished on; holding the tick",
            admitted.issue.number,
        )
        return None
    return _models._InReviewContext(admitted.gh, admitted.spec, admitted.issue, admitted.state, pull_request, number)


def _carried(
    context: _models._InReviewContext, admitted: _recovery_models.AdmittedCompletion,
) -> _delivery_records.PromptDeliverySnapshot | None:
    """The record the cursor carry is handed: the comments inside the captured stretches, read back; None unread.

    Whose those comments may be is `drift_delivery._quoted_back`'s to say. A
    capture with no frozen stretch hands the frozen reading, which names no
    comment.
    """
    stretches = admitted.capture.handoff.delivered
    if not stretches:
        return _captured_drift.frozen_reading(admitted)
    try:
        thread, conversation = _read_back(context, stretches)
    except Exception:  # noqa: BLE001 - a surface nobody could read holds the capture, never invalidates it
        log.warning(
            "issue=#%d could not read back the comments its captured drift resume quoted; holding the tick",
            admitted.issue.number,
        )
        return None
    return _drift_delivery._quoted_back(thread, conversation, context.state)


def _read_back(context: _models._InReviewContext, stretches: tuple) -> tuple[list, list]:
    """The comments inside `stretches` on the issue thread and, where they name one, among the
    unread conversation `drift._drift_unread_pr_conv` reads of the pull request.
    """
    pinned = context.state.comment_id
    read = context.gh.comments_after(context.issue, stretches[0], state_comment_id=pinned)
    thread = _inside(read, stretches)
    if len(stretches) == _ONE_STRETCH:
        return thread, []
    return thread, _inside(_drift._drift_unread_pr_conv(context), stretches[_ONE_STRETCH:])


def _inside(comments: list, stretches: tuple) -> list:
    """The `comments` numbered inside the first of `stretches`: above its first end, and through its second."""
    after, through = stretches[:_ONE_STRETCH]
    return [comment for comment in comments if after < comment.id <= through]
