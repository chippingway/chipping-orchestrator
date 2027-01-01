# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The closes a captured late revision's recovery reads, and the cancellation each asks for.

A close a poll latched (`engine/observations`) and one a fetch of the recovery's
own read (`engine/completion_closes`) both outrank every later reading of the
issue: forgotten, a reopening the next fetch shows would hand the capture on for
a cycle a close ended.

What such a close ends, and what stands where the cancellation is not confirmed,
is in `docs/state-machine.md#pinned-state` ("The captured-completion recovery").
"""
from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator
from dataclasses import replace
from functools import partial

from orchestrator.github import client as _client
from orchestrator.workflow.engine import (
    completion_closes as _completion_closes,
    completion_recovery_models as _recovery_models,
    observations as _observations,
)
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.stages.decomposition import (
    late_owner as _late_owner,
    late_owner_reading as _late_owner_reading,
    late_owner_settlement as _late_owner_settlement,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.implementing import captured_rereads as _rereads

log = logging.getLogger("orchestrator.workflow")


def seeing(admitted: _recovery_models.AdmittedCompletion) -> _recovery_models.AdmittedCompletion:
    """`admitted` over a client that keeps any close a fetch of its issue reads, for `unlatched` to answer.

    The dispatcher's own, where it admitted the capture over one
    (`engine/completion_closes.watching`), so a close kept there is not
    forgotten by a fresh client.
    """
    if isinstance(admitted.gh, _completion_closes.SeesItsCloses):
        return admitted
    return replace(admitted, gh=_completion_closes.SeesItsCloses(admitted.gh, admitted.issue.number))


def closed(gh: _client.GitHubClient, spec, issue, state) -> bool:
    """Ask for the cancellation of the cycle `state` names over a close read on `issue`; True.

    Where `_ended_again` does not take the cycle as ended, the close is latched
    for it.

    Only the cycle and the comment's identity are taken off `state`: the
    recovery's own state may already stage a cancellation a hold kept out of
    its write, so whether the cycle reads ended is the comment's to say. A
    `state` naming no cycle ends and latches nothing.
    """
    generation = _late_state.read_late_generation(state)
    if not generation.is_present:
        return True
    admitted = _LateContext(gh=gh, spec=spec, issue=issue, state=state, generation=generation)
    if _ended_again(admitted):
        return True
    log.warning(
        "issue=#%d its captured late revision's recovery read a close of cycle %d it could not record as ended; "
        "latching that close for every later barrier of this process to end the cycle on",
        issue.number, generation.cycle_id,
    )
    _observations.observe_close(spec.slug, issue.number, fresh=True)
    _observations.scope_close(spec.slug, issue.number, generation.cycle_id)
    return True


def stops(context: _LateContext) -> bool:
    """Whether a close a poll latched ends the revision's cycle, its cancellation asked for here."""
    return _late_owner._latch_stops(context) is not None


@contextlib.contextmanager
def rereading(admitted: _recovery_models.AdmittedCompletion, recovered: _LateContext) -> Iterator[None]:
    """Hold each strict edit in the block to the admission read again and, last, to `unlatched`.

    As the block is left, by a return or by anything it raised, a close
    observed behind its reads is handed to `closed` (`_ends_behind`).
    """
    try:
        with _rereads.rereads(admitted, every_edit=True, also=partial(unlatched, admitted, recovered)):
            yield
    finally:
        _ends_behind(admitted, recovered)


def unlatched(admitted: _recovery_models.AdmittedCompletion, context: _LateContext) -> bool:
    """Whether nothing reads the issue closed for the cycle: no latch, no fetch `seeing` kept."""
    seen = isinstance(admitted.gh, _completion_closes.SeesItsCloses) and admitted.gh.closed
    return not (seen or _late_owner_reading._latched_close(context))


def _ends_behind(admitted: _recovery_models.AdmittedCompletion, recovered: _LateContext) -> None:
    """Hand a close observed behind the recovery's reads, if one was, to `closed`.

    One was where the issue reads closed for the cycle (`unlatched`), or
    where `recovered` ended the cycle in a state a hold then withheld.
    """
    withheld = recovered.generation.cancelled and recovered.state.withheld
    if withheld or not unlatched(admitted, recovered):
        closed(admitted.gh, admitted.spec, admitted.issue, admitted.state)


def _ended_again(admitted: _LateContext) -> bool:
    """Ask for `admitted`'s cycle cancelled over the pinned comment read again; whether it is taken as ended.

    `admitted` is the cycle as the dispatch read it. Ended where the comment
    reads it cancelled, or carries no live cycle by its id -- one a restart's
    projection or a retirement took off, which no close ends twice. Not where
    the comment would not read, is one admission refuses or another than the
    dispatch read, or raised over the cancellation's write. A write the pinned
    writer declines without raising is not noticed, and answers ended.
    """
    try:
        fresh = admitted.gh.read_pinned_state(admitted.issue)
    except Exception:
        log.warning("issue=#%d could not read again the cycle a close ended", admitted.issue.number, exc_info=True)
        return False
    if not fresh.supported or fresh.comment_id != admitted.state.comment_id:
        return False
    context = _LateContext(
        gh=admitted.gh, spec=admitted.spec, issue=admitted.issue, state=fresh,
        generation=_late_state.read_late_generation(fresh),
    )
    live = context.generation.is_present and context.generation.cycle_id == admitted.generation.cycle_id
    if not live or context.generation.cancelled:
        return True
    try:
        _late_owner_settlement._cancelled(context)
    except Exception:
        log.warning("issue=#%d could not record the cycle a close ended", admitted.issue.number, exc_info=True)
        return False
    return True
