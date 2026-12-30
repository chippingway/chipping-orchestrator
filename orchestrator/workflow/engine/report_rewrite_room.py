# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether a rewrite's report debt was refused for nothing but the room on the pinned comment.

`report_rewrite_debt.records_rewrite` answers whether a rewrite is recorded,
and it refuses for two kinds of reason that a writer has to answer
differently: the comment's room, and everything else. `outgrows_the_comment`
tells the two apart. The debt is described in `docs/state-machine.md#pinned-state` ("The
rewritten-head report debt").
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import record_round_trips as _round_trips, report_rewrite_debt as _rewrite_debt


def outgrows_the_comment(state: PinnedState, rewrite: _rewrite_debt.RewriteDebt) -> bool:
    """Whether the debt owner refused `rewrite` over `state` for nothing but the comment's room.

    Asked once it has refused. Its other refusals are answered here as
    themselves -- a record that would not read back as written, a standing
    claim nobody can read, and one this rewrite cannot extend -- so whatever
    is left is the room the comment has. A refusal this reading does not know
    is answered as room too, which holds the handoff rather than letting a
    proved rewrite through without its debt.
    """
    if not _round_trips.round_trips(_rewrite_debt.RewriteDebt.recorded, _rewrite_debt.RewriteDebt.read, rewrite):
        return False
    if not _rewrite_debt.carries_rewrite_debt(state):
        return True
    standing = _rewrite_debt.read_rewrite_debt(state)
    return standing is not None and standing.retargeted(state, rewrite) is not None
