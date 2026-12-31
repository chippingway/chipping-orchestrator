# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a requirements-drift resume freezes before its launch, for the capture of the report it returns.

Every resume a requirements edit buys, and the replies `validating` and
`resolving_conflict` read as the rest of one, are launched on this road. What a
frozen record moved since proves about the capture is
`docs/state-machine.md#pinned-state` ("The captured-completion recovery").

What the road freezes is the one reading its run was handed, as that tick settles
it (`DriftReading`; `docs/state-machine.md#user-content-drift-detection`). Its
watermarks are the road's own to settle, as its tick settles them, so the
delivered report the capture becomes carries none of them, as the recording its
own tick makes carries none (`completion_routes.RouteContract.settles_input`): a
pair riding that report would be carried onto every later report superseding it,
and a requirements baseline settled late would move the issue back onto
requirements it has since left. No round settlement is frozen either: each road's
own disposition counts, resets, or hands on its round from the records below, and
a round frozen onto the report would be spent by a report with no
code in it, which spends none.

The park the resume answers is not among the frozen records: a spent run
ledger's park recorded while the capture waits is waited through, never a
proof it is stale.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from orchestrator.config import models as _config_models
from orchestrator.git.verification import probes as _probes
from orchestrator.git.worktrees import naming as _naming
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    completion_frozen as _frozen,
    completion_records as _records,
    completion_routes as _routes,
    delivery_settlement as _delivery_settlement,
    drift_delivery as _drift_delivery,
    report_delivery as _report_delivery,
    report_records as _report_records,
    thread_delivery as _thread_delivery,
)
from orchestrator.workflow.engine.delivery_fields import SURFACE_PR_CONVERSATION
from orchestrator.workflow.engine.delivery_records import PromptDeliverySnapshot
from orchestrator.workflow.stages.implementing.completion_roads import CompletionRoad, RoadCheckout
from orchestrator.workflow.state import WorkflowLabel

# The default set of records a drift road freezes, as the comment spells them at the launch.
FROZEN = (
    _pinned_keys.PR_NUMBER,
    _frozen.PUBLISHED_COMMIT,
    _frozen.PUBLISHED_LEASE,
    _frozen.PUBLISHED_PULL_REQUEST,
    _report_records.CURRENT_REPORT,
    _report_records.REPORT_HANDOFF,
    _pinned_keys.REVIEW_ROUND,
    _pinned_keys.CONFLICT_ROUND,
    _report_delivery.OWED_REPORT,
    _report_delivery.UNREPORTED_WORK,
    _report_delivery.OWED_ROUND_RESET,
    "requirements_drift_open",
)

# What a body edit read under `validating` freezes: the default records
# and the round that stage stood down for, which a reply to its drift park
# leaves out: that tells the two captures apart.
STOOD_DOWN = (*FROZEN, _pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND)

_RECEIPT = (_frozen.PUBLISHED_COMMIT, _frozen.PUBLISHED_LEASE, _frozen.PUBLISHED_PULL_REQUEST)

# What a conflict round's drift road freezes: the default records save
# the code-publication receipt, since its publication hands the gate the
# head its caller names and the receipt would admit the capture on another
# head (`completion_frozen.published_over`).
LEASED = tuple(field for field in FROZEN if field not in _RECEIPT)


@dataclass(frozen=True)
class DriftReading:
    """What one drift resume was handed: its report's requirements revision, and the watermarks its road advances.

    `delivered` is, on an open pull request read on two surfaces, what the
    prompt quoted on each for the recovery's cursor carry to vouch for, which
    no settlement writes: the issue thread's stretch, above what its excerpt
    left out and through the newest comment it read, and then -- where it
    read any -- the stretch of that pull request's conversation it quoted
    entire, above the reader's mark it was read over and through the newest
    comment it read there. Empty on every other road.
    """

    revision: str
    watermarks: tuple = ()
    delivered: tuple = ()

    @classmethod
    def settled_by(cls, delivery: PromptDeliverySnapshot, state: PinnedState, ahead: tuple = ()) -> DriftReading:
        """The frozen reading `delivery` is the record of, settled as its own pairs advance the comment `state` is.

        `ahead` is what the caller settles beside it, ahead of the delivery's own pairs.
        """
        settled = _delivery_settlement.consumed_pairs(delivery, state)
        return cls(delivery.requirements_revision or "", (*ahead, *settled))

    @classmethod
    def over_both_surfaces(cls, delivery: PromptDeliverySnapshot, state: PinnedState) -> DriftReading:
        """The two-surface reading `delivery` is the record of: its issue thread's half settled, and what each quoted.

        Every comment inside either stretch was quoted, or is nobody's input:
        the issue thread's as `DeliveredThread.quoted` says, and the pull
        request's because its conversation is quoted whole above the mark it
        was read over. Ids rise with time on both surfaces, so a comment
        written after a read is numbered past its stretch.
        """
        settled = cls.settled_by(_drift_delivery._settled_half(delivery), state)
        thread = _thread_delivery.DeliveredThread.quoted(delivery).recorded()
        quoted = [entry.id for entry in delivery.surface_provenance(SURFACE_PR_CONVERSATION)]
        if not quoted:
            return replace(settled, delivered=thread)
        floor = _read_above(state, min(quoted))
        return replace(settled, delivered=(*thread, floor, max(quoted)))


def _read_above(state: PinnedState, lowest: int) -> int:
    """The mark the pull request's conversation was read above, as `state` records it; 0 with none below `lowest`."""
    mark = _pinned_values.as_count(state.get(_pinned_keys.PR_LAST_COMMENT_ID))
    return mark if mark is not None and mark < lowest else 0


def launched_in(spec: _config_models.RepoSpec, number: int, state: PinnedState, worktree) -> RoadCheckout:
    """The checkout a resume is launched in: `worktree` on the branch the record pins, at its head as it is launched."""
    return RoadCheckout(worktree, _naming._resolve_branch_name(state, spec, number), _probes._head_sha(worktree))


def road(
    label: WorkflowLabel,
    state: PinnedState,
    reading: DriftReading,
    checkout: RoadCheckout,
    fields: tuple = FROZEN,
) -> CompletionRoad:
    """The drift road a resume on `label`, handed `reading`, is launched on in `checkout`, frozen over `fields`."""
    return CompletionRoad(_records.CompletionHandoff(
        route=_routes.CompletionRoute.REQUIREMENTS_DRIFT,
        origin=label,
        requirements_revision=reading.revision,
        watermarks=reading.watermarks,
        frozen=_frozen.frozen_over_the_comment(state, fields),
        delivered=reading.delivered,
    ), checkout)
