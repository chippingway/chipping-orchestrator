# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Take a child's own writer claim ahead of a parent's effect on it, and admit its record behind it.

Which effects on a child are made under its claim, why the parent's own does
not cover them, and how each answers a refused child are in
`docs/state-machine.md#per-tick-flow-workflowengineticktick` ("Per-tick flow").
"""
from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterable, Iterator, Mapping

from github.Issue import Issue

from orchestrator.github import pinned_refusal as _pinned_refusal
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.scheduler import writer_claims as _writer_claims
from orchestrator.workflow.engine import record_admission as _record_admission

log = logging.getLogger("orchestrator.workflow")


class ChildRefused(Exception):
    """A child's pinned record admission refuses, met by a parent's effect on that child.

    Raised by `admitted_child` and `write_seed`, with nothing written to the
    child and the refusal already said locally. Not a
    `pinned_refusal.RecordRefused`, which the dispatcher catches as a refusal
    of the issue it dispatched: a child's refusal abandons no parent handler.
    """


@contextlib.contextmanager
def held_child(
    gh: GitHubClient,
    owner_number: int,
    child_number: int,
    *,
    alongside: bool = False,
) -> Iterator[bool]:
    """Hold one child's writer claim for the body, or say it was refused.

    `alongside` is `writer_claims.issue_writer`'s.
    """
    with _writer_claims.issue_writer(
        gh.repo_id, int(child_number), alongside=alongside, repo_name=gh.repo_slug,
    ) as held:
        if not held:
            log.info(
                "issue=#%s leaving child #%s for a later pass: its writer "
                "claim was refused",
                owner_number, child_number,
            )
        yield held


@contextlib.contextmanager
def held_children(
    gh: GitHubClient,
    owner_number: int,
    child_numbers: Iterable[int],
    *,
    alongside: bool = False,
) -> Iterator[bool]:
    """Hold these children's writer claims for the body, and say if all were granted.

    Taken in order and stopped at the first refusal, which settles the answer;
    the claims already taken are given back as the body ends.
    """
    with contextlib.ExitStack() as claims:
        yield all(
            claims.enter_context(held_child(gh, owner_number, number, alongside=alongside))
            for number in child_numbers
        )


def admitted_child(owner_number: int, child: Issue, reading: PinnedState) -> PinnedState:
    """`reading` -- the child's pinned record, read under the claim the caller holds -- where admission takes it.

    Raises `ChildRefused` where admission refuses it, said locally first. A
    child with no authenticated pinned comment is admitted.
    """
    if _record_admission.refuses(reading, _left_unwritten(owner_number)):
        raise ChildRefused(f"child #{child.number} of issue #{owner_number} refused admission")
    return reading


def write_seed(gh: GitHubClient, owner_number: int, child: Issue, child_state: PinnedState) -> None:
    """Write a child's seed or repair whole, under the claim the caller holds.

    The writer raises `pinned_refusal.RecordRefused` over a record admission
    refuses -- a human's edit since the admitted reading is enough to leave
    one -- and it is raised again as `ChildRefused`. A write the writer
    declines without raising returns here as one it sent does.
    """
    try:
        gh.write_pinned_state(child, child_state)
    except _pinned_refusal.RecordRefused as refused:
        log.warning(
            "issue=#%s child #%s holds a pinned record admission refuses at its seed; %s",
            owner_number, child.number, _left_unwritten(owner_number),
        )
        raise ChildRefused(f"child #{child.number} of issue #{owner_number} refused at its seed") from refused


def admitted_children(
    gh: GitHubClient, owner_number: int, children: Mapping[int, Issue],
) -> dict[int, PinnedState] | None:
    """Each child's pinned record, read under the claims the caller holds, or None where any may not be acted on.

    A record admission refuses is said locally, and a read that fails is
    logged; the first of either ends the reading and answers None.
    """
    readings: dict[int, PinnedState] = {}
    for number, child in children.items():
        try:
            readings[number] = admitted_child(owner_number, child, gh.read_pinned_state(child))
        except ChildRefused:
            return None
        except Exception:
            log.exception(
                "issue=#%s leaving child #%s for a later pass: its pinned "
                "comment could not be read", owner_number, number,
            )
            return None
    return readings


def _left_unwritten(owner_number: int) -> str:
    """What a parent does with a child whose record admission refuses, as the local line says it."""
    return f"issue #{owner_number} writing nothing to it and leaving it for a later pass"
