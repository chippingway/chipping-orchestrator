# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Persist and read the pre-rewrite head, base, and count before a destructive reset.

A pinned write that raises an ordinary exception restores the caller's
in-memory state and refuses the rewrite; `RecordRefused` propagates. The
claim stays until the publication handoff or a proved rollback clears it in
its own durable write. Why it goes down before the reset is in
`docs/state-machine.md#pinned-state` ("Pending collapse").
"""
from __future__ import annotations

import logging

from orchestrator.github import pinned_refusal as _pinned_refusal
from orchestrator.typed_values import pinned_formats as _formats
from orchestrator.workflow.late_split import collapses as _collapses
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
)

log = logging.getLogger("orchestrator.workflow")


def _records_the_collapse(
    gate: _late_gate_models._Gate, head: str, base_sha: str, count: int,
) -> str:
    """Say what this squash is about to collapse, durably, before it does.

    A write that raises an ordinary exception is answered by NOT rewriting.
    The staged payload is put back exactly as it was found and the caller is
    handed the reason, so the approved commits stay on the branch and the
    next tick squashes them afresh -- rather than a collapse being made that
    nothing on the comment could ever account for. `RecordRefused`
    propagates for the dispatcher, with the payload still staged.

    Answers with the refusal, or "" where the write did not raise.
    """
    before = dict(gate.state.state_data)
    try:
        _collapses.record_pending_collapse(
            gate.state, head=head, base_sha=base_sha, count=count,
        )
    except _formats.InvalidLateValue as refused:
        return f"the squash could not be recorded before it ran ({refused})"
    try:
        gate.gh.write_pinned_state(gate.issue, gate.state)
    except _pinned_refusal.RecordRefused:
        # A record admission refuses is the dispatcher's to answer, not this catch's.
        raise
    except Exception:
        log.warning(
            "issue=#%d could not record the squash it was about to make of "
            "%s; leaving the approved commits on the branch",
            gate.issue.number, head, exc_info=True,
        )
        gate.state.state_data.clear()
        gate.state.state_data.update(before)
        return "the squash could not be recorded before it ran"
    return ""


def _claims_a_collapse(state) -> bool:
    """Whether this comment claims a squash somebody may not have finished.

    Presence rather than readability, which is the difference the caller acts
    on: a comment carrying no claim has nothing to recover, and one carrying a
    claim this build cannot read has a branch nobody can account for. Read
    through the fail-closed reader alone, the second would be waved past as
    the first -- and the branch it is about is the one that looks like it has
    nothing to squash.
    """
    return _collapses.carries_pending_collapse(state)


def _recorded_collapse(state) -> _collapses.LateCollapse | None:
    """The squash this issue began and may not have finished, or None."""
    return _collapses.read_pending_collapse(state)


def _forgets_the_collapse(state) -> None:
    """Drop the record of a squash nothing is waiting on any more.

    Staged rather than persisted, and every caller of it has a durable write
    of its own behind it. A process dying before that write
    comes back to a record still standing over a branch the recovery reads
    again and answers the same way -- an already-published collapse is
    finished a second time as the leased no-op it is, and an untouched branch
    is squashed afresh.

    Taken over the pinned STATE rather than over a gate, because the owner
    that finally drops one is the stage handoff, which has no candidate to
    build a gate around: past the push there is nothing left to decide about.
    """
    _collapses.clear_pending_collapse(state)
