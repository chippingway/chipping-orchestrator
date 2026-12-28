# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Deliver snapshot reclamation receipts to consumers while the owner remains open.

Each child's cycle-bound receipt is deduplicated from its thread under the
child's writer claim, over the child's pinned record read behind that claim
and held to admission. Close checks surround the reads and writes, and an
unreachable child -- one another poller on this host is writing, or one whose
record admission refuses -- keeps the notification obligation outstanding.
The receipt's rules are in
`docs/state-machine.md#_handle_umbrella-label-workflowumbrella`.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.workflow.engine import comments as _comments
from orchestrator.workflow.late_split import (
    ancestry as _ancestry,
)
from orchestrator.workflow.late_split.models import (
    LateGeneration,
)
from orchestrator.workflow.stages.decomposition import (
    child_claims as _child_claims,
    late_cleanup_state as _late_cleanup_state,
)
from orchestrator.workflow.stages.decomposition.models import _ChildScan

log = logging.getLogger("orchestrator.workflow")


# What a child is told when the snapshot it was created to reuse is reclaimed.
# Said once, at the moment it becomes true, so an issue reopened long after
# its owner closed still reads it rather than following a pointer to nothing.
_RELEASED_NOTICE = (
    "{mentions} the immutable snapshot this issue was created to reuse (from "
    "the split on #{owner}) has been reclaimed, now that every issue cut from "
    "it has ended. That ref is never recreated -- what made it worth reusing "
    "was that it provably carried one exact commit, and a ref pushed again "
    "from whatever is reachable now proves nothing. If this issue is "
    "reopened, it is parked before any implementation starts: continuing "
    "means an ordinary change, or an explicit new split cycle on #{owner}, "
    "which preserves a candidate of its own.\n\n{marker}"
)


def _release_consumers(
    walk: _late_cleanup_state._Pass, generation: LateGeneration, ref: str, proven: _ChildScan,
) -> tuple[LateGeneration, bool]:
    """Let every child cut from this ref know it is gone, once each.

    Answers with the record this left and whether ALL of them were reached.
    Every consumer is attempted before that answer is given -- one child this
    pass could not reach is not a reason to leave the rest untold.

    A cycle already CANCELLED tells none of them and answers "all told",
    because a cycle that owes no receipt has left none undelivered. A close
    observed between two of them stops the walk there: receipts already posted
    stay posted, the children left are told nothing and count as told, and a
    delivery that already failed still answers False.
    """
    if generation.cancelled:
        return generation, True
    marker = _ancestry.release_marker(
        owner=walk.issue.number,
        cycle=generation.cycle_id,
        generation=generation.generation,
    )
    told = True
    for consumer in generation.obligations.consumers:
        generation = _late_cleanup_state._observed_close(walk, generation)
        if generation.cancelled:
            break
        generation, delivered = _release(
            walk, proven, consumer, marker, generation,
        )
        told = delivered and told
    return generation, told


def _release(
    walk: _late_cleanup_state._Pass,
    proven: _ChildScan,
    consumer: int,
    marker: str,
    generation: LateGeneration,
) -> tuple[LateGeneration, bool]:
    """Say on one child that the ref it was cut from is gone.

    A COMMENT, and nothing else: this owner never writes a consumer's pinned
    state.

    Read off the scan the delete was proved on, not the one the pass opened
    with: that is the freshest reading of this child there is. A consumer that
    scan could not fetch, or whose thread could not be read or posted to,
    answers False -- the ref is gone either way, and a child that was never
    told is the one thing this step exists to prevent, so the obligation stays
    on the ledger until it can be. A writer claim another poller on this host
    holds, and a record admission refuses, answer False the same way.
    """
    child = proven.issues.get(int(consumer))
    if child is None:
        log.warning(
            "issue=#%d reclaimed a snapshot but could not reach consumer #%d "
            "to tell it; the obligation stays owed until it can",
            walk.issue.number, int(consumer),
        )
        return generation, False
    try:
        with _child_claims.held_child(walk.gh, walk.issue.number, child.number, alongside=True) as held:
            if held:
                _child_claims.admitted_child(walk.issue.number, child, walk.gh.read_pinned_state(child))
                return _told(walk, child, marker, generation)
    except _child_claims.ChildRefused:
        return generation, False
    except Exception:
        log.exception(
            "issue=#%d could not tell consumer #%d its snapshot is gone",
            walk.issue.number, int(consumer),
        )
    return generation, False


def _told(
    walk: _late_cleanup_state._Pass,
    child: Issue,
    marker: str,
    generation: LateGeneration,
) -> tuple[LateGeneration, bool]:
    """Post this reclamation's receipt on one child unless it carries one.

    The latch is asked between the thread walk and the post: a close observed
    there posts nothing and still answers "told", for the reason
    `_release_consumers` gives.
    """
    if _comments.said_under(walk.gh, child, marker, thread=child.get_comments()) is not None:
        return generation, True
    generation = _late_cleanup_state._observed_close(walk, generation)
    if generation.cancelled:
        log.warning(
            "issue=#%d was observed closed while consumer #%s was being "
            "read; writing nothing to it",
            walk.issue.number, child.number,
        )
        return generation, True
    walk.gh.comment(child, _RELEASED_NOTICE.format(
        mentions=config.HITL_MENTIONS,
        owner=walk.issue.number,
        marker=marker,
    ))
    return generation, True
