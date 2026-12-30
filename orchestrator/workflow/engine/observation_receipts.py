# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Generation-scoped claims, receipt memos, and bounded thread scans.

What each claim keeps apart, and when a memo or a scan is owed again, are in
`docs/state-machine.md#stage-handlers` ("Closed-owner cleanup sweep").
A failed scan releases only the scan claim this attempt acquired."""
from __future__ import annotations

import contextlib
from dataclasses import dataclass

from orchestrator.scheduler import claim_notes as _claim_notes
from orchestrator.workflow.engine import observation_state as _observation_state


@dataclass(frozen=True)
class ReceiptClaim:
    """One poll's right to post one observation's receipt.

    `generation` is how many readings of the owner had been settled when the
    claim was taken: a claim handed back against a different one is over a
    reading settled while the post was still in flight, and the memo
    behind it belongs to nobody. `landed` is the cycle whose receipt this
    reading has already posted or found on the thread, if any.
    """

    key: tuple[str, int]
    generation: int
    landed: int | None = None


def claim_receipt_post(
    repo_slug: str, issue_number: int,
) -> ReceiptClaim | None:
    """Take the one right to post this observation's receipt, or None where another post holds it.

    A receipt already recorded for the reading in hand declines nothing by
    itself; the claim carries the cycle it named (`landed`). Handed back by
    `receipt_written` or `release_receipt_post`, never left standing.
    """
    key = _observation_state._owner_key(repo_slug, issue_number)
    with _observation_state._lock:
        if key in _observation_state._posting:
            return None
        _observation_state._posting.add(key)
        return ReceiptClaim(
            key=key,
            generation=_observation_state._settlements.get(key, 0),
            landed=_observation_state._receipted.get(key),
        )


def receipt_written(claim: ReceiptClaim, cycle_id: int) -> None:
    """Hand the claim back, and record that this reading's receipt for `cycle_id` is on the thread.

    The claim goes back either way; the receipt is recorded only where the
    reading is still the one the claim was taken for. A pass that settled the
    observation in the meantime has already dropped the memo on purpose.
    """
    with _observation_state._lock:
        _observation_state._posting.discard(claim.key)
        if _observation_state._settlements.get(claim.key, 0) != claim.generation:
            return
        _observation_state._receipted[claim.key] = int(cycle_id)
        # The thread has a receipt on it now, so the one look it owed is owed
        # again.
        _observation_state._scanned.pop(claim.key, None)


def release_receipt_post(claim: ReceiptClaim) -> None:
    """Hand the claim back, recording no receipt behind it."""
    with _observation_state._lock:
        _observation_state._posting.discard(claim.key)


@contextlib.contextmanager
def scanning_receipt(
    repo_slug: str, issue_number: int, cycle_id: int, *, repo_id: int | None = None,
):
    """Whether this process still owes this owner's thread one look for this cycle.

    The claim is taken as this is ENTERED rather than once the walk has
    answered, so a thread that carries no receipt is not walked again every
    dispatch. The look is owed again after a walk for a different cycle, after a
    receipt is recorded (`receipt_written`), and once another poller on this host
    has held the issue since the walk, as the claim notes say given the
    repository's id.

    The claim survives a body that returns and not one that raises, since a
    listing that raised proved neither answer.
    """
    key = _observation_state._owner_key(repo_slug, issue_number)
    walk = (int(cycle_id), _claim_notes.moment())
    with _observation_state._lock:
        walked = _observation_state._scanned.get(key)
        claimed = walked is None or walked[0] != walk[0] or (
            repo_id is not None
            and not _claim_notes.undisturbed_since(repo_id, issue_number, walked[1])
        )
        if claimed:
            _observation_state._scanned[key] = walk
    try:
        yield claimed
    except Exception:
        if claimed:
            with _observation_state._lock:
                if _observation_state._scanned.get(key) == walk:
                    _observation_state._scanned.pop(key)
        raise
