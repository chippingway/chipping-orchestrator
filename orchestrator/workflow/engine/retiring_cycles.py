# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The cycle-retirement window a concurrent close observation must recognize.

A retirement takes the cycle identity off the record a write before the barrier
that answers a close, and a restart puts a fresh one on it. Each window here
keeps a close read around its write from being lost, or from ending the wrong
cycle. The argument for the first is in `docs/state-machine.md#stage-handlers`
("Closed-owner cleanup sweep") and for the second in
`docs/architecture.md#process-model`.
"""
from __future__ import annotations

import contextlib
import math
from dataclasses import dataclass

from orchestrator.scheduler import claim_notes as _claim_notes
from orchestrator.workflow.engine import observation_state as _observation_state


@dataclass
class RetiringCycle:
    """One worker's retirement window, and what landed inside it.

    Mutable where `ReceiptClaim` is frozen, because the answer is not known
    when the window opens: `observed` is written as the window CLOSES, under
    the lock that closes it, and says whether a close latched by then ends this
    cycle.

    Built before the write it covers rather than by the `with` that holds it,
    so the answer outlives the block that decided it.
    """

    key: tuple[str, int]
    cycle_id: int
    repo_id: int | None = None
    observed: bool = False

    @contextlib.contextmanager
    def held(self):
        """Advertise this cycle for as long as the retirement write runs.

        What the window OBSERVED is taken as it closes, under the same lock
        that closes it; what a barrier taken earlier would miss is in
        `docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a
        cleared split actually does"). A close that does not end THIS cycle is
        not this retirement's to put back, and is not reported.

        A cycle id of zero is no cycle at all -- an umbrella the initial
        decomposer made retires nothing -- and advertising one would have a
        poll keep a reading against an identity nothing could ever correlate
        it to. Nothing is advertised and nothing is observed.

        A poller in another process on this host reads none of that, so the
        cycle is noted on the writer claim this worker holds as well, where a
        poller the claim refuses asks for it. That note outlives the window:
        it stands for the rest of the hold, because what the other poller
        cannot tell from outside is whether the close it read landed before
        this write or inside it, and a close kept over a cycle this hold went
        on to retire is reconciled under the claim afterwards, where one
        dropped is lost. Nothing is noted where the repository id is not known, and
        `claim_notes.note_retirement` says where else.
        """
        if not self.cycle_id:
            yield
            return
        if self.repo_id is not None:
            _claim_notes.note_retirement(self.repo_id, self.key[1], self.cycle_id)
        with _observation_state._lock:
            _observation_state._retiring[self.key] = self.cycle_id
        try:
            yield
        finally:
            with _observation_state._lock:
                _observation_state._retiring.pop(self.key, None)
                self.observed = _observation_state._ends(self.key, self.cycle_id, self.repo_id)


def retiring(
    repo_slug: str, issue_number: int, cycle_id: int, repo_id: int | None = None,
) -> RetiringCycle:
    """The window one retirement is made inside, before it is held.

    `repo_id` is the client's numeric repository id, which keys the writer
    claim the window is noted on.
    """
    return RetiringCycle(
        key=_observation_state._owner_key(repo_slug, issue_number),
        cycle_id=int(cycle_id),
        repo_id=repo_id,
    )


@contextlib.contextmanager
def restarting(repo_slug: str, issue_number: int):
    """Hold older closes off the cycle a restart of this issue writes, for as long as the write runs and after it.

    The restart is this process's own write under the issue's writer claim,
    so no claim note says it happened: a close read before it would otherwise
    pass for one no other poller disturbed, and end the fresh cycle it
    predates (`observation_state._ends`). Fenced from before the write lands,
    since a poll may read the fresh record while the write has yet to
    return, and from then on at the moment the write ended -- however it
    ended, since one that raised may still have landed. A close scoped to a
    cycle by a read is unaffected: only the read moment is fenced.
    """
    key = _observation_state._owner_key(repo_slug, issue_number)
    with _observation_state._lock:
        _observation_state._restarted[key] = math.inf
    try:
        yield
    finally:
        moment = _claim_notes.moment()
        with _observation_state._lock:
            _observation_state._restarted[key] = moment


def cycle_being_retired(
    repo_slug: str, issue_number: int,
) -> int | None:
    """The cycle a worker is retiring off this record right now, if any."""
    with _observation_state._lock:
        return _observation_state._retiring.get(_observation_state._owner_key(repo_slug, issue_number))
