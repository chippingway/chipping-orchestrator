# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The launch identity and closed event vocabularies of the lifetime run budget.

What each phase and each reason records is in
`docs/observability.md#analytics-sink-analytics_log_path` ("Agent-run budget
records")."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class BudgetPhase(StrEnum):
    """Which step of an issue's agent-run budget one record is."""

    RESERVED = "reserved"
    STARTED = "started"
    EXHAUSTED = "exhausted"
    EXTENDED = "extended"


class ExhaustionReason(StrEnum):
    """Which way the allowance a refused launch met had run out."""

    ALLOWANCE_SPENT = "allowance_spent"
    ALLOWANCE_EXCEEDED = "allowance_exceeded"


@dataclass(frozen=True)
class AgentRunLaunch:
    """The launch a charge is taken for, as a record may name it.

    The fingerprint is what the ledger charges under; the stage and the role
    are what an operator reads a launch by.
    """

    fingerprint: str
    stage: str
    agent_role: str
