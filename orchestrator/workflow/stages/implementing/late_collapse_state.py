# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Persist and read the pre-rewrite head, base, and count before a destructive reset.

A pinned write that raises an ordinary exception restores the caller's
in-memory state and refuses the rewrite; `RecordRefused` propagates. The
claim stays until the publication handoff or a proved rollback clears it in
its own pinned write. Why it goes down before the reset is in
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
    """Write what this squash is about to collapse, before it does.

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

    Presence rather than readability (`collapses.carries_pending_collapse`),
    so a claim this build cannot read still answers True.
    """
    return _collapses.carries_pending_collapse(state)


def _recorded_collapse(state) -> _collapses.LateCollapse | None:
    """The squash this issue began and may not have finished, or None."""
    return _collapses.read_pending_collapse(state)


def _forgets_the_collapse(state) -> None:
    """Drop the record of a squash nothing is waiting on any more.

    Staged rather than persisted: the clearing lands with whatever pinned
    write the caller makes behind it. Taken over the pinned state rather than
    a gate.
    """
    _collapses.clear_pending_collapse(state)
