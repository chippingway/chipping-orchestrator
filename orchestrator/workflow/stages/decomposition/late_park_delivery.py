# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Deliver and reconcile the notice a durable late park owes its issue.

The delivery rules for a park's sentence are on `late_park_notice` at
`docs/state-machine.md#pinned-state` and in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("The owner read a
finished run has to pass").

Retry-cap delivery and reconciliation emit their audit phases beside
the effects they describe. Park reasons, watermark updates, and the shared
pinned write are read directly from ``late_park_state``; this owner never calls
back into the decisions in ``late_parks``.
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.workflow.engine import (
    guards as _guards,
    retry_park_state as _retry_park_state,
    retry_values as _retry_values,
)
from orchestrator.workflow.stages.decomposition import late_notice as _late_notice, late_park_state as _late_park_state
from orchestrator.workflow.stages.decomposition.late_models import _LateContext, _StagedPark

log = logging.getLogger("orchestrator.workflow")


def _release_staged_park(context: _LateContext) -> None:
    """Say what a park already recorded is for, if it still owes a sentence.

    The obligation is dropped between the post and the write, which is the
    only order that fails the right way: a crash in that window leaves the
    sentence owed by a thread that already has it, which the next tick's
    `_reconcile_notice_delivery` finds and discharges -- repeating the comment
    only where that read cannot be taken -- rather than dropping one nobody
    ever said.

    A sentence for a park whose record no longer holds its verdict whole is
    not said at all: it stays owed, and goes with that park when the
    adjudication such a record buys takes it down.
    """
    staged = context.staged_park
    if staged is None:
        return
    context.staged_park = None
    delivered = _late_notice._filled(context, staged)
    if delivered is None:
        log.warning(
            "issue=#%d owes the notice for park %s, but its record no longer "
            "holds the verdict that park waits on; leaving it owed",
            context.issue.number, staged.reason,
        )
        return
    _guards._park_awaiting_human(
        context.gh,
        context.issue,
        context.state,
        f"{config.HITL_MENTIONS} {delivered}",
        reason=staged.reason,
    )
    context.state.set(_late_park_state._PARK_REASON, staged.reason)
    _late_notice._notice_settled(context)
    _audit_retry_cap(context, staged, _retry_values.RetryCapPhase.DELIVERED)
    _late_park_state._persist(context)


def _reconcile_notice_delivery(context: _LateContext) -> None:
    """Discharge an obligation the thread shows was already discharged.

    Asked ahead of even the owed owner read; why is "Undelivered park notice"
    under `docs/state-machine.md#pinned-state`.

    Both halves a failed write was carrying are put back: the obligation
    is dropped, and the consumed watermark is ratcheted to the comment that
    actually carried it -- the id a park's own mention is supposed to move it
    to, and the one the follow-up's own at-most-once check is scoped by.

    Nothing is said here and nothing is decided. A notice the thread does not
    carry is left exactly as it was, for the retry below to say.
    """
    owed = _late_notice._owed_notice(context)
    if owed is None:
        return
    delivered = _late_notice._delivered_id(context, owed)
    if delivered is None:
        return
    log.info(
        "issue=#%d already carries the notice for park %s; recording it as "
        "said rather than saying it twice",
        context.issue.number, owed.reason,
    )
    _late_notice._notice_settled(context)
    _late_park_state._mark_replies_read(context, delivered)
    _audit_retry_cap(context, owed, _retry_values.RetryCapPhase.RECONCILED)
    _late_park_state._persist(context)


def _redeliver_park_notice(context: _LateContext) -> None:
    """Say what a standing park is for, if a refused comment never did.

    The tick's own snapshot is what it is said on, which is the same standing
    every park taken BEFORE a run has: the issue was fetched seconds ago by
    the poll that routed it here, and nothing has been paid for since.

    Nothing is said for an absent or cancelled generation -- a cancelled
    cycle's parks explain a candidate nobody is adjudicating any more, on an
    issue somebody closed -- nor for a park a fresh attempt supersedes
    (`_SUPERSEDED_PARKS`, timeout and snapshot failure among them): that
    attempt runs just below this and either retires the park or re-takes it
    and says the reason it fails for now.
    """
    generation = context.generation
    if not generation.is_present or generation.cancelled:
        return
    owed = _late_notice._owed_notice(context)
    if owed is None or owed.reason in _late_park_state._SUPERSEDED_PARKS:
        return
    log.info(
        "issue=#%d is parked as %s with its notice unsaid; posting it now",
        context.issue.number, owed.reason,
    )
    context.staged_park = owed
    _release_staged_park(context)


def _audit_retry_cap(
    context: _LateContext,
    staged: _StagedPark,
    phase: _retry_values.RetryCapPhase,
) -> None:
    """Report a spent-budget park's step on the budget's own stream.
    """
    if staged.reason != _late_park_state.PARK_RETRY_CAP:
        return
    _retry_park_state.RETRY_CAP_PARK.emit(context.gh, context.issue, context.state, phase)
