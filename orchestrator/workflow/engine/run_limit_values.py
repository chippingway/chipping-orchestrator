# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Lifetime run-limit notice records, audit phases, and pinned park fields."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine.run_ledger_models import AgentRunLedger

# The durable reason a spent lifetime ledger parks under. It is a wire string
# on live issues.
PARK_AGENT_RUN_LIMIT = "agent_run_limit"

# The sentence the standing park has still to say out loud, and the reading it
# was written for, spelled without the mention the delivery prefixes.
AGENT_RUN_LIMIT_NOTICE = "agent_run_limit_notice"

# The park a spent ledger took the issue off, recorded when the run-limit park
# goes up and put back by the grant that takes it down (`DisplacedPark`).
AGENT_RUN_LIMIT_DISPLACED = "agent_run_limit_displaced"

_DISPLACED_AWAITING = "awaiting_human"

_DISPLACED_REASON = "park_reason"

_NOTICE_MESSAGE = "message"

_NOTICE_ALLOWANCE = "allowance"

_NOTICE_SPENT = "spent"

_RUN_LIMIT_EVENT = "agent_run_limit"


class RunLimitPhase(StrEnum):
    """Which step of an agent-run-limit park one audit record describes.

    What each one records is in `docs/observability.md#audit-event-log-event_log_path`
    ("Audit event log").
    """

    DELIVERED = "delivered"
    RECONCILED = "reconciled"
    STANDING = "standing"
    GRANTED = "granted"
    REFUSED = "refused"


@dataclass(frozen=True)
class OwedNotice:
    """One sentence a park still owes, and the exhaustion it explains, by the counts the sentence quotes."""

    message: str
    allowance: int
    spent: int

    def explains(self, ledger: AgentRunLedger) -> bool:
        """Whether this sentence is about the exhaustion the ledger reads."""
        return self.allowance == ledger.allowance and self.spent == ledger.used


@dataclass(frozen=True)
class DisplacedPark:
    """The park a spent ledger's park went up in front of.

    A reason that is the run-limit park's own is no park to go back to -- it is
    a flag a road took down and left its reason behind -- so `standing` reads
    it as none.
    """

    awaiting: bool = False
    reason: str | None = None

    @classmethod
    def standing(cls, state) -> DisplacedPark:
        """The park this state is waiting on right now."""
        reason = state.get(_pinned_keys.PARK_REASON)
        if reason == PARK_AGENT_RUN_LIMIT or not isinstance(reason, str):
            reason = None
        return cls(awaiting=bool(state.get(_pinned_keys.AWAITING_HUMAN)), reason=reason)

    @classmethod
    def recorded(cls, record) -> DisplacedPark:
        """The park one record names; one that is no object, or whose flag is not `true`, names none."""
        if not isinstance(record, dict):
            return cls()
        awaiting = record.get(_DISPLACED_AWAITING) is True
        reason = record.get(_DISPLACED_REASON)
        return cls(
            awaiting=awaiting,
            reason=reason if awaiting and isinstance(reason, str) else None,
        )

    def as_record(self) -> dict:
        """The pinned shape of this park."""
        return {
            _DISPLACED_AWAITING: self.awaiting,
            _DISPLACED_REASON: self.reason,
        }
