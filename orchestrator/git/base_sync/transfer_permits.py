# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Ask the publication permit over the recovery's frozen entry.

What the permit is granted on is in
`docs/state-machine.md#pinned-state` ("Exemption identity and rotation").
"""
from __future__ import annotations

from dataclasses import replace as _replace

from orchestrator.git.base_sync.models import (
    _AutoRebaseRecoveryContext,
)
from orchestrator.git.base_sync.state import log


def _permits_the_publication(
    context: _AutoRebaseRecoveryContext, local_head: str, rewrite=None,
) -> bool:
    """Whether the permit still licenses this recovery to publish.

    Asked BEFORE the gated publication rather than left to it. The gate's answer
    to a permit that declines, unless the gate is held to the permit alone, is
    the ordinary cumulative reading, which is right for a
    rebase deciding whether to publish and wrong on a recovery twice over: a
    count under the ceiling reports a publication landed with the verdict
    still on the commit a human ruled on, and a count over it routes an
    adjudicated change into a second adjudication with a pull request already
    open over the work. The one refusal measured after all is in
    `docs/state-machine.md#base-refresh` ("Base refresh").

    Asked over `rewrite`, or over the record the grant left where none is handed
    in. A grant over that record re-writes nothing, since the payload it would
    stage is the one already on the comment; one over `rewrite` is handed to the
    pinned writer before this answers (`late_transfer._persisted`).

    The entry is frozen here for the same reason the permit needs one at all:
    it is the pull request read ahead of the push, and the terms the record
    claims are checked against it rather than against themselves. An entry that
    cannot be frozen licenses nothing.
    """
    from orchestrator.workflow.stages.implementing import (
        late_overflow as _overflow,
        late_records as _records,
        late_transfer as _transfer,
    )
    from orchestrator.workflow.stages.implementing.late_gate_models import _Entered
    gate = _records._gate(
        context.gh, context.spec, context.issue, context.state,
        context.worktree,
    )
    entered = _Entered(
        head=context.pending_pre_rebase_sha or "",
        reconciling=True,
        candidate=local_head,
    )
    entry = _overflow._frozen_entry(gate, entered)
    if not entry.is_frozen:
        log.warning(
            "issue=#%d auto-rebase recovery cannot enter the publication its "
            "interrupted rewrite was made against (%s); the transfer it owes "
            "is left standing",
            context.issue.number, entry.refusal,
        )
        return False
    gate = _replace(
        gate, entry=entry, candidate=local_head, reconciling=True,
        rewrite=rewrite,
    )
    return bool(_transfer._carried_over(gate, local_head))
