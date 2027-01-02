# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read the replay identity an interrupted auto-rebase attempt recorded, and the base it was made onto.

The base tip the replay was made onto is no member of the group read whole here
(`_PENDING_REWRITE_KEYS`), and is read apart from it (`_recorded_onto`), so an
attempt that names no tip still reads whole. What each field records, and what
tells an absent record from one in flight and from a damaged one, is in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.auto_rebase.models import (
    _PendingRewrite,
)
from orchestrator.workflow.auto_rebase.state import (
    _PENDING_REWRITE_BASE,
    _PENDING_REWRITE_PR,
    _PENDING_REWRITE_SHA,
    _PENDING_REWRITE_STAGE,
)
from orchestrator.workflow.state import WorkflowLabel
from orchestrator.workflow.transitions import publishes_onto_a_pull_request

# The group an attempt's record of its own replay is read by, whole or not at all.
# Neither the base tip (`_recorded_onto`) nor the announcement mark, a checkpoint
# about a finish rather than about the replay, is one of its members.
_PENDING_REWRITE_KEYS = (
    _PENDING_REWRITE_SHA, _PENDING_REWRITE_PR, _PENDING_REWRITE_STAGE,
)


def _pending_rewrite(state: PinnedState) -> _PendingRewrite:
    """The record one interrupted attempt left of the replay it made.

    Terms that read whole with no head under them answer an attempt still in
    flight, and members all absent or null answer a record nobody wrote. Anything else
    short of whole answers damaged. That takes in a head with the terms missing,
    since nothing writes that order, and a head that is no whole object id, since
    compared against one read off a checkout it would either never match or match
    something nothing ever wrote.
    """
    recorded = state.get(_PENDING_REWRITE_SHA)
    number = state.get(_PENDING_REWRITE_PR)
    stage = _recorded_stage(state.get(_PENDING_REWRITE_STAGE))
    if not _pinned_values.whole_number(number) or number <= 0 or stage is None:
        return _PendingRewrite(damaged=_claims_a_record(state))
    if recorded is None:
        return _PendingRewrite(pr_number=number, stage=stage)
    if not _formats.is_hex_of(recorded, _formats.COMMIT_LENGTHS):
        return _PendingRewrite(damaged=True)
    return _PendingRewrite(sha=recorded, pr_number=number, stage=stage)


def _recorded_onto(state: PinnedState) -> str:
    """The base tip the attempt's replay was recorded as made onto, or "" where it carries no whole commit id."""
    recorded = state.get(_PENDING_REWRITE_BASE)
    return recorded if _formats.is_hex_of(recorded, _formats.COMMIT_LENGTHS) else ""


def _claims_a_record(state: PinnedState) -> bool:
    """Whether a comment with unreadable terms claims an attempt anyway: a member carries something but null."""
    return any(
        state.get(key) is not None for key in _PENDING_REWRITE_KEYS
    )


def _recorded_stage(recorded: object) -> WorkflowLabel | None:
    """The stage a record names, or None where no publication onto a pull request is entered from it."""
    try:
        stage = WorkflowLabel(recorded)
    except ValueError:
        return None
    return stage if publishes_onto_a_pull_request(stage) else None
