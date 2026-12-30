# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the evidence policy of a landed automatic base rewrite decided, and what it decided on.

Five routes rather than a pass and a fail, because what the finish owes the
landed head differs for each: FRESH and CARRIED bring evidence to record,
FAILED a run that did not pass, and REVIEWER and MOVED nothing to record,
whatever a run of the commands came to. What leads to each route, and what the
finish does with it, is in `docs/state-machine.md#pinned-state` ("The
verification-evidence transaction", its base-rewrite evidence bullets).

Data and the one staging it implies, nothing that writes.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from orchestrator.git.verification.models import VerifyResult
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    verification_carry_forward as _carry_forward,
    verification_local_runs as _local_runs,
    verification_settlement_state as _settlement,
)
from orchestrator.workflow.engine.report_evidence_models import ReportEvidence


class RewriteEvidenceRoute(StrEnum):
    """Which evidence the landed head of an automatic base rewrite is routed with."""

    FRESH = "fresh"
    CARRIED = "carried"
    REVIEWER = "reviewer"
    FAILED = "failed"
    MOVED = "moved"


@dataclass(frozen=True)
class RewriteEvidence:
    """One evidence decision for a landed rewrite.

    `invalidates` is whether the current evidence answers for the pull request
    no longer, as read before any command ran
    (`rewrite_evidence.invalidates_current`). `refusal` is why no evidence is
    recorded -- on REVIEWER, what kept the commands from running, or a passing
    run that binds nothing; on MOVED, what moved or could not be read again --
    in the proof's own verdicts, so a reading nobody could take still HOLDS.
    `run` is the run made for the rewritten head, whatever it turned out to
    test; None where nothing ran.
    `fresh` is what a FRESH run binds and `carry` what a CARRIED decision
    licenses.
    """

    route: RewriteEvidenceRoute
    invalidates: bool = False
    refusal: ReportEvidence | None = None
    run: VerifyResult | None = None
    fresh: _local_runs.LocalRunEvidence | None = None
    carry: _carry_forward.CarryForward | None = None

    @property
    def reason(self) -> str:
        """The sentence `refusal` refuses with, or "" where nothing was refused."""
        return "" if self.refusal is None else self.refusal.refusal

    def stages(self, state: PinnedState) -> bool:
        """Retire the current evidence into history where this decision invalidates it; whether it moved.

        Through the settlement owner's own retirement, so the record keeps its
        whole binding and the comment's room is measured; False, with the
        state untouched, where nothing is invalidated or the comment has no room
        for the entry. The caller writes.
        """
        return self.invalidates and _settlement.retire_current_evidence(state)
