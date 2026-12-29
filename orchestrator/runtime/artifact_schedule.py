# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""When the polling process owes itself another artifact maintenance pass.

The pass, and every hold it runs under, are `artifacts`'. What this owner
answers is only whether a turn is owed between two polling passes, and whether
a turn already handed out may still start once those holds are taken.

How each cadence spends a turn, and what a restart costs, are in
`docs/architecture.md#process-model` ("Artifact maintenance cadence").
"""
from __future__ import annotations

import datetime
import logging
import time
from zoneinfo import ZoneInfo

from orchestrator import config

# The channel `artifacts` reports every pass on, for the reason given there.
log = logging.getLogger("orchestrator.worktree_lifecycle")

# How long a window's turn that deferred before reclaiming anything waits
# before it is attempted again. What it spaces out is the cost of an attempt
# rather than of a pass: one closes admission and may wait out the barrier's
# whole bound on the work already admitted, so a busy night is asked a handful
# of times instead of once a poll.
_WINDOW_RETRY_SECONDS = 900.0

_LAPSED_LOG = (
    "artifact maintenance deferred: no unspent cleanup window was open once "
    "this host was quiet and held, so nothing was touched"
)


def _window_opened_on(
    window: tuple[datetime.time, datetime.time], zone: ZoneInfo | None,
) -> datetime.date | None:
    """The local date the window open right now opened on, or `None` outside it.

    The date is the window's name. An end earlier than its start crosses
    midnight, and the hours after midnight belong to the window that opened
    the evening before.
    """
    start, end = window
    local = datetime.datetime.fromtimestamp(time.time(), tz=zone)
    clock = local.time()
    if start < end:
        return local.date() if start <= clock < end else None
    if start <= clock:
        return local.date()
    if clock < end:
        return local.date() - datetime.timedelta(days=1)
    return None


class DueGate:
    """When this run owes another maintenance pass, and whether it may start.

    The interval's turn is spent when it is handed out, since a pass that found
    the host busy and retried would close admission and wait on it once a poll.
    A window's is spent only by the pass that gets past every deferral.
    """

    def __init__(self) -> None:
        self._spent: float | None = None
        self._spent_window: datetime.date | None = None
        self._deferred_at: float | None = None
        self._admitted = False

    def due(self) -> bool:
        """Whether a pass is owed now: the window's when set, else the interval's."""
        window = config.TERMINAL_ARTIFACT_CLEANUP_WINDOW
        if window is None:
            return self._interval_due()
        if self._deferred_at is not None and (
            time.monotonic() - self._deferred_at < _WINDOW_RETRY_SECONDS
        ):
            return False
        opened = _window_opened_on(
            window, config.TERMINAL_ARTIFACT_CLEANUP_TIMEZONE,
        )
        return opened is not None and opened != self._spent_window

    def admitted(self) -> bool:
        """Whether the pass handed a turn may start now, spending a window if so.

        The interval's turn was spent when `due` handed it out, so there is
        nothing left to ask. A window is read again, because the barrier's
        wait and the handover of the host both take time the window may not
        have had left, and whichever window is open now is the one spent.
        """
        window = config.TERMINAL_ARTIFACT_CLEANUP_WINDOW
        if window is None:
            return True
        opened = _window_opened_on(
            window, config.TERMINAL_ARTIFACT_CLEANUP_TIMEZONE,
        )
        if opened is None or opened == self._spent_window:
            log.info(_LAPSED_LOG)
            return False
        self._spent_window = opened
        self._admitted = True
        return True

    def settle(self) -> None:
        """Close the attempt `due` handed out, dating it unless it spent a window.

        Dated after the pass returns rather than when it was handed out,
        because the barrier and the handover both wait before a deferral is
        known, and the retry is owed its whole spacing after that. Only a
        window reads the date: the interval's deferral is already the rest of
        its interval.
        """
        if not self._admitted:
            self._deferred_at = time.monotonic()
        self._admitted = False

    def _interval_due(self) -> bool:
        """Whether the interval has elapsed, taking its turn if it has."""
        asked = time.monotonic()
        if self._spent is not None and (
            asked - self._spent < config.TERMINAL_ARTIFACT_CLEANUP_INTERVAL_SECONDS
        ):
            return False
        self._spent = asked
        return True
