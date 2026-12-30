# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Immutable lifetime run-ledger snapshots and the phase of a standing reservation."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class RunPhase(StrEnum):
    """How far the launch the latest charge was taken for has got."""

    RESERVED = "reserved"
    STARTED = "started"


@dataclass(frozen=True)
class AgentRunLedger:
    """One issue's agent-run allowance, spend, and latest charge, as a tick reads them.

    `configured` is what the setting says right now and `allowance` is what
    this issue is actually held to; they differ only where the issue carries
    an allowance of its own.
    """

    configured: int
    allowance: int
    used: int
    reservation: RunPhase | None
    fingerprint: str | None = None

    @property
    def unlimited(self) -> bool:
        """Whether the allowance in force bounds nothing at all."""
        return self.allowance <= 0

    @property
    def spent(self) -> bool:
        """Whether the allowance in force has nothing left to give; an unlimited one is never spent."""
        return self.remaining == 0

    @property
    def remaining(self) -> int | None:
        """How many runs are left under the allowance, if it bounds any.

        None where the allowance is unlimited. Floored at zero rather than
        reported negative: a count past the allowance is an ordinary reading --
        an issue that spent runs under a wider ceiling, or under none -- and
        what it has left is nothing.
        """
        if self.unlimited:
            return None
        return max(self.allowance - self.used, 0)

    def pending_for(self, fingerprint: str) -> bool:
        """Whether a charge is standing, unspawned, for exactly this launch."""
        return (
            self.reservation is RunPhase.RESERVED
            and self.fingerprint == fingerprint
        )
