# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a handed change request's developer launch is held to at the run circuit, the launch boundary.

The circuit charges and starts the launch requests after the handoff last held
it to what stands -- long enough for another road to move that, to park the
issue awaiting a human, or to start a launch of this very identity without the
owed count, which nothing tells from this one. So the launch goes to the
circuit owed once (`run_charge_state.OwedLaunch`) behind this hold. Nothing
here writes: a refusal launches nobody and leaves the verdict handed. What the
circuit asks of the hold, and when, is in `docs/state-machine.md#pinned-state`
("The agent-run circuit").
"""
from __future__ import annotations

import logging
from collections.abc import Callable

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import review_verdict_records as _verdict_records, run_ledger as _run_ledger
from orchestrator.workflow.engine.run_charge_state import OwedLaunch
from orchestrator.workflow.stages.implementing.state import _DEV_SESSION_ID
from orchestrator.workflow.stages.validating import (
    models as _models,
    review_claims as _claims,
    review_comment as _review_comment,
    review_coverage as _review_coverage,
    review_verdicts as _verdicts,
)

log = logging.getLogger("orchestrator.workflow")

# What every reading the launch is charged and started from has to spell as the
# last one the hold took in did.
_HELD_RECORDS = (*_review_comment._BOUND_RECORDS, *_review_comment._PARK)


def owed_launch(
    context: _models._RequestedChanges,
    handed: _verdict_records.ReturnedVerdict,
    rules_out_a_start: Callable[[PinnedState], bool],
) -> OwedLaunch:
    """The developer launch `handed` owes once, held to the comment as `context.state` carries it now.

    For a caller that has just held the launch to what stands, over the
    comment read again, and has carried that reading onto `context.state`:
    the first reading the circuit takes is measured against that one, kept here
    before the caller stages anything of its own over it. `rules_out_a_start`
    is the handoff's own reading of the run ledger
    (`review_handoffs.HandedLaunch.owed`), asked of the readings the circuit
    charges or starts from.
    """
    hold = _LaunchHold(context, handed, rules_out_a_start)
    return OwedLaunch(at=handed.handed, resolves=hold.resolves, stands=hold.stands)


class _LaunchHold:
    """What one handed change request's developer launch is held to, across the readings the circuit takes.

    Each reading it accepts is laid over the state the launch is made from,
    and remembered there as the comment's (`review_comment._Reread.lays_over`):
    the circuit carries onto that state only the fields its own writes
    changed, and the size gate's own writes around a push write that state
    whole, so anything else another road wrote there would be put back by them
    to the comment the handoff read.
    """

    def __init__(
        self,
        context: _models._RequestedChanges,
        handed: _verdict_records.ReturnedVerdict,
        rules_out_a_start: Callable[[PinnedState], bool],
    ) -> None:
        self._context = context
        self._handed = handed
        self._rules_out_a_start = rules_out_a_start
        self._measured = dict(context.state.state_data)

    def resolves(self) -> bool:
        """Whether the whole subject the request was reviewed on resolves as it was recorded, right behind the charge.

        The head, the requirements, and the report at its location are nowhere
        on the pinned comment, so the circuit's reading of it cannot see a
        push, an edit of the issue, or a human editing the report in place. A
        subject nobody could read is no proof it stands either.
        """
        context = self._context
        resolved = _review_coverage._subject_still_stands(
            context.gh, context.issue, context.state, self._handed.subject,
        )
        if resolved is not True:
            log.warning(
                "issue=#%d the subject its reviewer's change request stands on "
                "did not resolve as recorded behind its developer's charge; "
                "launching nobody", context.issue.number,
            )
        return resolved is True

    def stands(self, reading: PinnedState) -> bool:
        """Whether the launch still stands on `reading`, a comment the circuit is about to write from, which it keeps.

        The reading is of the very comment the launch's state names: one
        pinned in its place since is where every later reader looks, and the
        writes behind the developer's run, made through the id that state
        holds, would land on a comment nobody reads. The verdict is still the
        one handed; the feedback anchor, read as the fixing stage's replay
        reads it, still names the post the verdict records; `_HELD_RECORDS` are
        where the last reading had them; the evidence the request claims is
        still settled; and its run ledger rules out a start of this launch too,
        save where the state in hand already records this launch's own start:
        the circuit merges every charge it takes back onto that state, so a
        recovery prompt recognizes its own start. A reading that stands is laid
        over the launch's state and is what the next is measured from.
        """
        handed = self._handed
        anchor = _pinned_values.as_recorded_number(reading.get(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID))
        stands = reading.comment_id == self._context.state.comment_id
        stands = stands and self._allows_start(reading)
        stands = stands and handed.anchor is not None and anchor == handed.anchor
        stands = stands and _verdicts.read_returned_verdict(reading) == handed
        if stands and handed.evidence is not None:
            stands = _claims.claim_standing(reading, handed.evidence) is _claims.ClaimStanding.SETTLED
        if stands and not _review_comment._moved(reading.state_data, self._measured, _HELD_RECORDS):
            accepted = _review_comment._Reread(stood=True, read=dict(reading.state_data))
            accepted.lays_over(self._context.state, self._measured)
            self._measured = accepted.read
            return True
        log.warning(
            "issue=#%d what its reviewer's change request stands on moved on "
            "the pinned comment, or another comment was pinned in its place, by "
            "the time its developer was charged; launching nobody",
            self._context.issue.number,
        )
        return False

    def _allows_start(self, reading: PinnedState) -> bool:
        """Whether the ledger on `reading` leaves this launch to be made, or the state in hand records its own start.

        A replacement needs an empty session pin both when planned and when charged or started.
        """
        at = self._handed.handed
        planned = self._context.state
        if _run_ledger.replacement_owed(reading, at) and (
            planned.get(_DEV_SESSION_ID) is not None or reading.get(_DEV_SESSION_ID) is not None
        ):
            return False
        return _run_ledger.owed_start_stands(planned, at) or self._rules_out_a_start(reading)
