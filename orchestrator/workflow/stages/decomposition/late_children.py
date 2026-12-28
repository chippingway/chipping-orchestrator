# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Walk a late-split manifest while guarding each child creation and seeding step.

The owner is read before each slice. Each created child is recorded before
the close latch is checked again, so cancellation cannot strand an unnamed
issue or seed one its owner stopped wanting. Each created child's drift
baseline is hashed off the create's answer, ahead of its record and its seed,
so nothing that lands on the child in between becomes what it was created
saying. Why the owner is asked around each step is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a cleared
split actually does").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.stages.decomposition import (
    late_child_adoption as _late_child_adoption,
    late_child_records as _late_child_records,
    late_owner as _late_owner,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.decomposition.models import _SplitPlan

log = logging.getLogger("orchestrator.workflow")


def _create_late_children(
    context: _LateContext, manifest: tuple, snapshot_ref: str,
) -> _SplitPlan | None:
    """Create or adopt every child of this split, in the crash-safe order.

    Returns the populated plan, or None when the loop stopped early -- a
    child that could not be created, recorded, or seeded, or an owner the
    close-check below found closed or unreadable. Either way the caller
    creates nothing further; which of the two it was is on the record.
    """
    # Read before `_prepared` writes it: a count already there is the only
    # evidence a previous pass got as far as creating anything, and it is what
    # decides whether the orphan lookup below is worth a repository walk.
    resumed = context.state.get(_pinned_keys.EXPECTED_CHILDREN_COUNT) is not None
    _late_child_records._prepared(context, manifest)
    walk = _late_child_records._ChildWalk(
        plan=_SplitPlan.start(list(manifest), True),
        known=context.generation.split_children,
        snapshot_ref=snapshot_ref,
        resumed=resumed,
    )
    for index, child in enumerate(manifest):
        # Index 0 gets its own reading too, rather than borrowing the
        # caller's: `_prepared` above is a remote write, and a close landing
        # inside it would otherwise still open the first child.
        if _stopped(context, index):
            _late_child_records._sealed(context, walk)
            return None
        if not _placed(context, walk, index, child):
            _late_child_records._sealed(context, walk)
            return None
    return walk.plan


def _placed(
    context: _LateContext, walk: _late_child_records._ChildWalk, index: int, child: dict,
) -> bool:
    """Establish one slice's child, in the order a crash in it is safe in.

    Create or adopt, then record, then seed -- and False anywhere means the
    loop creates nothing further, with the record saying whether that was a
    park or the cancellation a latched close earned. The create's answer is
    hashed at the first of the three and held in memory only: a pass that
    stops anywhere past it leaves the next one no baseline to offer the seed
    (`child_baseline.seed`).
    """
    created = _late_child_adoption._child_issue(context, walk, index, child)
    if created is None:
        return False
    if not _late_child_records._recorded(context, walk, index, created, child):
        return False
    if _stopped_seeding(context, created):
        return False
    return _late_child_records._seeded(context, walk, created, child)


def _stopped_seeding(context: _LateContext, created: Issue) -> bool:
    """Whether a close latched inside the create stops this child's seed.

    A child recorded and never seeded is a state the record already
    describes: the body carries the marker the create stamped into it, and
    the child's pinned comment carries nothing.
    """
    if _late_owner._latch_stops(context) is None:
        return False
    log.warning(
        "issue=#%d was observed closed while child #%d was being created; "
        "recording it and writing nothing to it",
        context.issue.number, created.number,
    )
    return True


def _stopped(context: _LateContext, index: int) -> bool:
    """Whether this issue has stopped wanting the children from here on.

    The reading is the guard's own and so is what it writes: a closed owner
    is marked cancelled where the loop stands, an unreadable one parks with
    the read owed, and only an open one lets the next child be opened.
    """
    if _late_owner._still_wanted(context) is None:
        return False
    log.warning(
        "issue=#%d is no longer known to want its split; creating none of "
        "its children from slice %d on", context.issue.number, index,
    )
    return True
