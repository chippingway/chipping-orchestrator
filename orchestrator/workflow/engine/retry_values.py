# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Retry decisions, notice phases, and pinned keys for the daily retry budget."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

# The durable reason an exhausted budget parks under. It is a wire string on
# live issues.
PARK_RETRY_CAP = "retry_cap"

# The sentence the standing park has still to say out loud, spelled without
# the mention the delivery prefixes.
RETRY_CAP_NOTICE = "retry_cap_notice"

# How many of the attempts a continuation bought are still unspent. Any value
# but null is what says this issue runs on grants rather than on the setting
# (`retry_ledger._granted_attempts`).
RETRY_CAP_CONTINUED = "retry_cap_continued"

# What one continuation buys. Spelled here because it is the bound the notice
# quotes when the attempt is spent, as well as the number written down.
_GRANTED_ATTEMPTS = 1

# Which stage's spawn ran out, since the budget is shared between stages.
RETRY_CAP_STAGE = "retry_cap_stage"

_RETRY_CAP_EVENT = "retry_cap"

# A fixed window per issue rather than a rolling one: enough to stop a stuck
# issue from burning a day of tokens, and cheap enough to read off two fields.
_WINDOW = timedelta(hours=24)


class RetryCapPhase(StrEnum):
    """Which step of a retry-cap park one audit record describes.

    What each one records is in `docs/observability.md#audit-event-log-event_log_path`
    ("Audit event log").
    """

    DELIVERED = "delivered"
    RECONCILED = "reconciled"
    STANDING = "standing"
    CONTINUED = "continued"


@dataclass(frozen=True)
class RetryDecision:
    """What one stage's spawn was told, and the accounting behind it.

    `cap` is the bound that was actually in force: what one continuation buys on
    an issue that runs on a grant, and the configured cap everywhere else.
    """

    allowed: bool
    stage: str
    cap: int
    spent: int
    window_start: str | None
