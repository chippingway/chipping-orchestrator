# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Reference-counted publication holds that defer close-observation settlement.

Only the final release spends a deferred settlement. Where a hold starts, and
what a postponed settlement is kept for, are in
`docs/state-machine.md#stage-handlers` ("Closed-owner cleanup sweep")."""
from __future__ import annotations

import contextlib

from orchestrator.workflow.engine import observation_state as _observation_state


def claim_publication(repo_slug: str, issue_number: int) -> None:
    """Hold this issue's readings, once more where a hold already stands: the holds nest."""
    key = _observation_state._owner_key(repo_slug, issue_number)
    with _observation_state._lock:
        _observation_state._publishing[key] = _observation_state._publishing.get(key, 0) + 1


def release_publication(repo_slug: str, issue_number: int) -> None:
    """Give one hold back, and settle what the last of them postponed.

    The release and the drop it discharges are ONE critical section, because
    between them this owner would be holding neither: a poll latching a fresh
    close there would have it erased by a settlement taken for the reading
    before it, and its receipt memo with it, while the generation moved twice
    for one settlement. So a settle arriving as the last hold goes is either
    under this lock -- deferred, and taken here -- or past it and taken for
    itself, and there is no third moment for it to arrive in.
    """
    key = _observation_state._owner_key(repo_slug, issue_number)
    with _observation_state._lock:
        held = _observation_state._publishing.get(key, 0) - 1
        if held > 0:
            _observation_state._publishing[key] = held
            return
        _observation_state._publishing.pop(key, None)
        if key in _observation_state._deferred:
            _observation_state._deferred.discard(key)
            _observation_state._settled(key)


@contextlib.contextmanager
def publishing(repo_slug: str, issue_number: int):
    """One hold, for a caller whose whole use of it is one block."""
    claim_publication(repo_slug, issue_number)
    try:
        yield
    finally:
        release_publication(repo_slug, issue_number)
