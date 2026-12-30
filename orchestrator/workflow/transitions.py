# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Declare the workflow transition graph and its publication and base-refresh stage sets.

The forward spine and explicit interrupt sources share the same label
vocabulary. The publication check and the rewrite evidence read those exact
stage sets, so neither can disagree with the graph. Why the late size gate's
edges are declared is in
`docs/state-machine.md#typed-states-and-the-transition-guard`.
"""
from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from orchestrator.workflow.state import WorkflowLabel

_DETOUR_TO_RESOLVING: frozenset[WorkflowLabel] = frozenset(
    (
        WorkflowLabel.VALIDATING,
        WorkflowLabel.DOCUMENTING,
        WorkflowLabel.IN_REVIEW,
        WorkflowLabel.FIXING,
    ),
)

# The stages that push onto an open pull request. Each owes the edge to an
# adjudication that `implementing` has, and is owed the edge back.
_ENTER_ADJUDICATION_PUBLISHED: frozenset[WorkflowLabel] = frozenset(
    (
        WorkflowLabel.VALIDATING,
        WorkflowLabel.DOCUMENTING,
        WorkflowLabel.IN_REVIEW,
        WorkflowLabel.FIXING,
        WorkflowLabel.RESOLVING_CONFLICT,
    ),
)

_FORWARD: Mapping[
    WorkflowLabel | None, frozenset[WorkflowLabel]
] = MappingProxyType({
    None: frozenset((WorkflowLabel.DECOMPOSING, WorkflowLabel.IMPLEMENTING)),
    WorkflowLabel.DECOMPOSING: frozenset(
        (
            WorkflowLabel.READY,
            WorkflowLabel.IMPLEMENTING,
            WorkflowLabel.BLOCKED,
            WorkflowLabel.UMBRELLA,
        ),
    ) | _ENTER_ADJUDICATION_PUBLISHED,
    WorkflowLabel.READY: frozenset(
        (WorkflowLabel.IMPLEMENTING, WorkflowLabel.DECOMPOSING),
    ),
    WorkflowLabel.BLOCKED: frozenset((WorkflowLabel.READY,)),
    WorkflowLabel.UMBRELLA: frozenset(
        (WorkflowLabel.DONE, WorkflowLabel.DECOMPOSING),
    ),
    WorkflowLabel.IMPLEMENTING: frozenset(
        (WorkflowLabel.VALIDATING, WorkflowLabel.DECOMPOSING),
    ),
    WorkflowLabel.VALIDATING: frozenset(
        (WorkflowLabel.DOCUMENTING, WorkflowLabel.FIXING),
    ),
    WorkflowLabel.DOCUMENTING: frozenset(
        (WorkflowLabel.IN_REVIEW, WorkflowLabel.VALIDATING),
    ),
    WorkflowLabel.IN_REVIEW: frozenset(
        (WorkflowLabel.FIXING, WorkflowLabel.VALIDATING),
    ),
    WorkflowLabel.FIXING: frozenset(
        (
            WorkflowLabel.VALIDATING,
            WorkflowLabel.RESOLVING_CONFLICT,
            WorkflowLabel.IN_REVIEW,
        ),
    ),
    WorkflowLabel.RESOLVING_CONFLICT: frozenset((WorkflowLabel.VALIDATING,)),
    WorkflowLabel.QUESTION: frozenset((WorkflowLabel.DONE,)),
    # Nothing routes an issue into `discussion`, so the only edges it needs are
    # its two endings: the design was taken, or it was not.
    WorkflowLabel.DISCUSSION: frozenset(
        (WorkflowLabel.DONE, WorkflowLabel.REJECTED),
    ),
    WorkflowLabel.DONE: frozenset(),
    WorkflowLabel.REJECTED: frozenset(),
})

_INTERRUPT_SOURCES: Mapping[
    WorkflowLabel, frozenset[WorkflowLabel]
] = MappingProxyType({
    WorkflowLabel.DONE: frozenset(
        (
            WorkflowLabel.IMPLEMENTING,
            WorkflowLabel.VALIDATING,
            WorkflowLabel.DOCUMENTING,
            WorkflowLabel.IN_REVIEW,
            WorkflowLabel.FIXING,
            WorkflowLabel.RESOLVING_CONFLICT,
        ),
    ),
    # The last three are the late gate's cancellation, `done` among them as the
    # only edge declared out of a terminal.
    WorkflowLabel.REJECTED: frozenset(
        (
            WorkflowLabel.IMPLEMENTING,
            WorkflowLabel.VALIDATING,
            WorkflowLabel.DOCUMENTING,
            WorkflowLabel.IN_REVIEW,
            WorkflowLabel.FIXING,
            WorkflowLabel.RESOLVING_CONFLICT,
            WorkflowLabel.DECOMPOSING,
            WorkflowLabel.UMBRELLA,
            WorkflowLabel.DONE,
        ),
    ),
    WorkflowLabel.RESOLVING_CONFLICT: _DETOUR_TO_RESOLVING,
    WorkflowLabel.DECOMPOSING: _ENTER_ADJUDICATION_PUBLISHED,
})


def _mutable_forward_transitions(
) -> dict[WorkflowLabel | None, set[WorkflowLabel]]:
    """Copy the forward graph into mutable target sets."""
    return {
        forward_source: set(forward_targets)
        for forward_source, forward_targets in _FORWARD.items()
    }


def _add_interrupt_transitions(
    allowed: dict[WorkflowLabel | None, set[WorkflowLabel]],
) -> None:
    """Fold each target's exact interrupt sources into the graph."""
    for target, sources in _INTERRUPT_SOURCES.items():
        for interrupt_source in sources:
            allowed[interrupt_source].add(target)


def _freeze_transitions(
    allowed: dict[WorkflowLabel | None, set[WorkflowLabel]],
) -> dict[WorkflowLabel | None, frozenset[WorkflowLabel]]:
    """Freeze each source's target set; the mapping holding them stays an ordinary dict."""
    return {
        allowed_source: frozenset(edges)
        for allowed_source, edges in allowed.items()
    }


def build_allowed_transitions(
) -> dict[WorkflowLabel | None, frozenset[WorkflowLabel]]:
    """Compose the forward spine with exact interrupt sources."""
    allowed = _mutable_forward_transitions()
    _add_interrupt_transitions(allowed)
    return _freeze_transitions(allowed)


ALLOWED_TRANSITIONS = build_allowed_transitions()


def publishes_onto_a_pull_request(label: WorkflowLabel | None) -> bool:
    """Whether this stage pushes onto a pull request the remote already has.

    The five the size gate can take an issue out of over a published pull
    request, named off the same set the edges to the adjudication are built
    from so the two cannot drift. Derived instead -- from "has an edge to
    `workflow:decomposing`" -- it would admit `workflow:implementing`, whose
    own gate routes there too and whose approval carries no pull-request head
    because its push is the one that opens the pull request.
    """
    return label in _ENTER_ADJUDICATION_PUBLISHED


def rebased_by_the_base_refresh(label: WorkflowLabel | None) -> bool:
    """Whether the per-tick base refresh rebases this stage's published branch.

    The four states that detour to `workflow:resolving_conflict` when that
    rebase leaves conflicted files, named off the same set those edges are
    built from so the two cannot drift. It is the five above minus
    `workflow:resolving_conflict` itself, which owns its rebase rather than
    being driven through one.
    """
    return label in _DETOUR_TO_RESOLVING
