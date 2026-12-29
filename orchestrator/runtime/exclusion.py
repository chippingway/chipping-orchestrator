# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which process on this host may take its artifacts, and which one is live.

One file, and one rule over it: a polling run holds it SHARED, giving it up
only for its own pass, and a maintenance pass, whoever runs it, holds it
EXCLUSIVE for as long as it acts. A polling run whose lock does not work polls
on without it. What each claim says to the other processes,
and which side waits, are in `docs/architecture.md#process-model` ("Host
exclusivity", "Which side waits"). The per-candidate gates under it are a
second line and not a substitute: the quiet period reads a modification time,
and a worker that has not written yet leaves none.

A presence may only be handed over from a process that has stopped admitting
and drained. Nothing here can see a scheduler, so the caller composing the two
owns that order, as `runtime/artifacts.py` does with its own barrier around the
handover (`docs/architecture.md#process-model`, "The order between them").

`flock` rather than the presence of a file, because a lock is released when the
process holding it dies however it dies. A host powered off mid-pass comes back
with a stale file and no lock; a marker or a pid file would come back holding
this host's artifacts hostage until an operator noticed.

The file sits under `WORKTREES_DIR` because that is the resource being spent:
two processes over one checkout root meet on it, and two over roots of their
own do not.
"""
from __future__ import annotations

import contextlib
import fcntl
import logging
from collections.abc import Iterator
from typing import TextIO

from orchestrator.runtime import host_lock as _host_lock

log = logging.getLogger("orchestrator")


def _handed_over(lock_file: TextIO) -> bool:
    """Give a presence up and try to take the host in its place.

    The two halves are one step because nothing may sit between them: what the
    caller is doing is trading a claim that says work may be running here for
    one that says nothing is.
    """
    fcntl.flock(lock_file, fcntl.LOCK_UN)
    return _host_lock._taken(lock_file, fcntl.LOCK_EX)


def _restored(lock_file: TextIO, sole: bool) -> None:
    """Give the host back if it was taken, and take the presence again."""
    if sole:
        fcntl.flock(lock_file, fcntl.LOCK_UN)
    _host_lock._waited(lock_file, fcntl.LOCK_SH)


class UnclaimedHost:
    """A host claim that was not taken, under which no pass may act.

    A polling run carries it and polls, since refusing to poll because a
    tidying job cannot be coordinated would trade the workflow for the disk. A
    pass carries it and does nothing.
    """

    taken = False

    @contextlib.contextmanager
    def exclusive(self) -> Iterator[bool]:
        """No pass may act on a host this process could not claim."""
        yield False


class ExclusiveHost:
    """The host already held exclusively, by a run that does nothing else."""

    taken = True

    @contextlib.contextmanager
    def exclusive(self) -> Iterator[bool]:
        """Already the sole claimant, until `artifact_exclusivity` gives the host back."""
        yield True


class SharedHost:
    """A polling run's own presence, and the handover its pass needs.

    A pass refused the host defers, whether a conflicting lock was already held
    or was granted between the presence going and the host being asked
    for, and takes its presence back once no other pass holds the host.

    A lock that stops working in the handover is the one case with no good
    answer, so it takes the least bad one: the pass does not act, and the
    presence is asked for again anyway. Where that fails too, the run polls
    without a claim on a host nothing can be coordinated on -- which is where a
    run whose lock never worked starts, and it is said out loud both times.
    """

    def __init__(self, lock_file: TextIO) -> None:
        self._lock_file = lock_file

    taken = True

    @contextlib.contextmanager
    def exclusive(self) -> Iterator[bool]:
        """Hand this run's presence over to its own pass, and take it back.

        Called from inside the caller's own barrier, which is what makes the
        gap between the two locks a gap in which this process has nothing
        running.
        """
        try:
            sole = _handed_over(self._lock_file)
        except OSError as error:
            _host_lock._unusable(error)
            sole = False
        try:
            yield sole
        finally:
            self._restored(sole)

    def _restored(self, sole: bool) -> None:
        """Give the host back, and take this run's presence again."""
        try:
            _restored(self._lock_file, sole)
        except OSError as error:
            _host_lock._unusable(error)


HostClaim = UnclaimedHost | ExclusiveHost | SharedHost


@contextlib.contextmanager
def polling_presence() -> Iterator[HostClaim]:
    """Say that a live polling process is on this host, for the whole run.

    Waited for rather than attempted, however long a pass holds the host. A
    lock that does not work answers with `UnclaimedHost` instead.
    """
    lock_file = _host_lock._opened()
    if lock_file is None:
        yield UnclaimedHost()
        return
    with lock_file:
        try:
            _host_lock._waited(lock_file, fcntl.LOCK_SH)
        except OSError as error:
            _host_lock._unusable(error)
            yield UnclaimedHost()
            return
        try:
            yield SharedHost(lock_file)
        finally:
            fcntl.flock(lock_file, fcntl.LOCK_UN)


@contextlib.contextmanager
def artifact_exclusivity() -> Iterator[HostClaim]:
    """Take this host's artifacts for one run, or answer that they were not taken.

    Not waited for. A refusal, like a lock that does not work, answers with
    `UnclaimedHost`, and the run defers whole.
    """
    lock_file = _host_lock._opened()
    if lock_file is None:
        yield UnclaimedHost()
        return
    with lock_file:
        try:
            sole = _host_lock._taken(lock_file, fcntl.LOCK_EX)
        except OSError as error:
            _host_lock._unusable(error)
            yield UnclaimedHost()
            return
        if not sole:
            log.info(
                "another orchestrator process holds this host's artifacts; "
                "deferring the whole maintenance pass",
            )
            yield UnclaimedHost()
            return
        try:
            yield ExclusiveHost()
        finally:
            fcntl.flock(lock_file, fcntl.LOCK_UN)
