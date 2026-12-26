# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Guard late outcomes and child activation with the current owner reading.

Completion is claimed before reading the owner. Open, closed, and unreadable
answers settle through their corresponding effects before a staged park
is released or discarded. What each answer costs, and why the claim precedes
the read, is in `docs/workflow.md#the-size-gate-and-the-late-adjudication`
("The owner read a finished run has to pass"); the barriers before each
irreversible step are in `docs/state-machine.md#stage-handlers` ("Closed-owner
cleanup sweep").
"""
from __future__ import annotations

import logging
from types import MappingProxyType

from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.decomposition import (
    late_outcome as _late_outcome,
    late_owner_reading as _late_owner_reading,
    late_owner_settlement as _late_owner_settlement,
    late_park_delivery as _late_park_delivery,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext, _OwnerState
from orchestrator.workflow.stages.decomposition.late_result_models import _LateDisposition

log = logging.getLogger("orchestrator.workflow")


# What each owner reading's settlement writes before anything is said: the
# cancellation a closed owner persists, the claim an open one drops, and the
# park an unreadable one takes.
_SETTLES = MappingProxyType({
    _OwnerState.CLOSED: _late_owner_settlement._cancelled,
    _OwnerState.OPEN: _late_owner_settlement._cleared,
    _OwnerState.UNREADABLE: _late_owner_settlement._unreadable,
})

# The readings whose settlement then says what it staged, once it may
# (`_may_post`): the notice a park this tick staged still owes, or the park an
# unreadable owner took.
_SAYS = frozenset((_OwnerState.OPEN, _OwnerState.UNREADABLE))

def _reconcile_pending_owner_check(
    context: _LateContext,
) -> _LateDisposition | None:
    """Take again the owner read an earlier tick could not, if one is owed.

    Answers None when there is nothing owed, and also when the read succeeded
    -- the tick carries on with the park cleared and its follow-up said. A
    closed owner and one that still cannot be read are the whole of what the
    tick did.
    """
    generation = context.generation
    if not generation.is_present or generation.cancelled:
        return None
    if not generation.owner_check_pending:
        return None
    reading = _guarded_owner(context)
    if reading == _OwnerState.CLOSED:
        return _LateDisposition.CANCELLED
    if reading == _OwnerState.UNREADABLE:
        return _LateDisposition.PARKED
    return None


def _still_wanted(context: _LateContext) -> _LateDisposition | None:
    """Whether the split may take its next irreversible step, or why not.

    None is the only answer that lets one happen. A closed owner ends the
    cycle where it stands; an unreadable one parks with the read left owed.
    """
    reading = _guarded_owner(context)
    if reading == _OwnerState.OPEN:
        return None
    if reading == _OwnerState.CLOSED:
        return _LateDisposition.CANCELLED
    return _LateDisposition.PARKED


def _guarded_owner(context: _LateContext) -> _OwnerState:
    """Read this generation's owner fresh, and record what the answer costs.

    The one call every completed late run passes through before it is acted
    on, and it is entered PAST a claim rather than making one; a caller whose
    own write did not carry
    it gets the claim here, which costs a write and is not the same as reading
    an owner nothing would bring a tick back to.

    Each answer then persists what it means before anything external happens
    (`_SETTLES`): an open owner drops the claim, a closed one persists the
    cancellation, and an unreadable one leaves the claim exactly where it was
    written and takes its park. Only behind that write is anything said
    (`_SAYS`) -- what was staged, or the unreadable owner's park -- and only
    once the issue lets it (`_may_post`). A held one writes and releases
    nothing at all: the claim stands as written, and what was staged stays
    owed -- as it does behind an open or unreadable one whose settlement did
    not land, its state withheld, or whose issue a recovery reads once more,
    behind that settlement's write, as anything but open and unheld.
    """
    if not _already_claimed(context.generation):
        _late_outcome._completed(context)
    reading = _late_owner_reading._read_owner(context)
    settles = _SETTLES.get(reading)
    if settles is not None:
        settles(context)
    if reading in _SAYS and _may_post(context):
        _late_park_delivery._release_staged_park(context)
    context.staged_park = None
    return reading


def _may_post(context: _LateContext) -> bool:
    """Whether the owner read's settlement may say what it owes: its write landed, and the issue read once more is open.

    A settlement whose write did not land, its state withheld, says nothing,
    and nor does one whose cycle a close already ended. A recovery's context
    asks of its issue (`_LateContext.owner_holds`), so the owner is read once
    more right before the post
    (`late_owner_reading._read_owner`): a close it shows ends the cycle on
    the cancellation's own road, and any answer but an open, unheld issue
    says nothing. Any other context's settlement says what it owes with no
    further request.
    """
    if context.state.withheld or context.generation.cancelled:
        return False
    if context.owner_holds is None:
        return True
    reading = _late_owner_reading._read_owner(context)
    if reading == _OwnerState.CLOSED:
        _late_owner_settlement._cancelled(context)
    return reading == _OwnerState.OPEN


def _already_claimed(generation: LateGeneration) -> bool:
    """Whether the read this guard is about to take is already owed durably.

    The precondition every caller is supposed to arrive having met, asked
    rather than assumed. Which phases count is the completion's own answer
    (`late_outcome._CLAIM_PHASES`).
    """
    return (
        generation.owner_check_pending
        and generation.phase in _late_outcome._CLAIM_PHASES
    )


def _latch_stops(context: _LateContext) -> _LateDisposition | None:
    """Whether a latched close forbids the step that is about to happen.

    The barrier for every irreversible step whose own moment is too tight for
    a request. It is the LATCH alone rather than the
    whole guard, because those steps sit where a claim would be wrong -- a
    claim names `owner_check`, and writing it over whatever boundary the tick
    actually reached is the rewind the record refuses -- and because it costs
    nothing: no request, and no write at all on an issue still reading open.

    A cycle already cancelled answers None, because there is nothing left
    here to end and the gate above routes it to its ending anyway.
    """
    if not context.generation.is_present or context.generation.cancelled:
        return None
    if not _late_owner_reading._latched_close(context):
        return None
    _late_owner_settlement._cancelled(context)
    return _LateDisposition.CANCELLED


def _still_activating(context: _LateContext) -> _LateDisposition | None:
    """Whether the children this transaction made may be started.

    The last full owner read and the only one past the retirement, so it is
    asked without the claim every earlier barrier takes: the generation now
    stands at `cleaning_up`, and a claim writes `owner_check` over that -- the
    very boundary the whole-ledger rule reads to decide whether a ref may go.
    The closure checks after it ask the latch alone (`_latch_stops`); the
    activation walk still reads the parent for a pause or backlog hold and
    proves the supersession before a release.

    Three answers still, and the two that stop are not the same stop. A closed
    owner -- latched, or reported so by GitHub between the retirement write
    and this read -- ends the cycle: the mark goes down, no child is started,
    and the ending settles what the transaction already put on the remote. An
    unreadable one starts nothing and ends nothing; the umbrella's own walk
    takes the same reading on its next dependency poll, which is the retry the
    activation always had.
    """
    reading = _late_owner_reading._read_owner(context)
    if reading == _OwnerState.OPEN:
        return None
    if reading == _OwnerState.CLOSED:
        _late_owner_settlement._cancelled(context)
        return _LateDisposition.CANCELLED
    log.warning(
        "issue=#%d could not be re-read before its children were started; "
        "leaving them where they are for the umbrella's own walk",
        context.issue.number,
    )
    return _LateDisposition.SETTLED
