# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Durable late-child walk records, cancellation seals, and ancestry seeding.

The parent records every created issue before seeding it, and seeds it only
under the child's own writer claim, off the child's record read behind that
claim and held to admission. The seed carries the drift baseline the
child's create answered where this pass made the create, and none for a child
an earlier pass made; a record already carrying a baseline keeps it
(`child_baseline.seed`). A close seen inside the child read
prevents its write, a record admission refuses parks the split as a refused
claim does with nothing written to the child, and a resumed walk seals only
after every possible unrecorded child has been accounted for. Why is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a cleared
split actually does").
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace

from github.Issue import Issue

from orchestrator.typed_values import pinned_formats as _formats
from orchestrator.workflow.engine import usage as _usage
from orchestrator.workflow.late_split import lineage as _lineage, phases as _late_phases
from orchestrator.workflow.late_split.models import LateFailure
from orchestrator.workflow.late_split.obligations import LateResource, LateResourceKind, LateResourceState
from orchestrator.workflow.stages.decomposition import (
    child_baseline as _child_baseline,
    child_claims as _child_claims,
    late_child_content as _late_child_content,
    late_outcome as _late_outcome,
    late_owner as _late_owner,
    late_park_state as _late_park_state,
    late_parks as _late_parks,
    state as _state,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.decomposition.models import _SplitPlan

log = logging.getLogger("orchestrator.workflow")


_EXPECTED_CHILDREN = "expected_children_count"

_DEP_GRAPH = "dep_graph"

_CHILD_CREATE_PARK = (
    "the committed candidate for this issue was adjudicated as a split and "
    "its snapshot is safe, but {child} could not be created, recorded, or "
    "seeded. The snapshot ref and every child already created are recorded on "
    "this issue; the next tick adopts them and continues from the same "
    "manifest without re-running any agent."
)

# How the park names a child whose own pinned record admission refuses.
_UNADMITTED_CHILD = "{described}, whose pinned record this orchestrator does not admit,"


@dataclass
class _ChildWalk:
    """One pass over a split manifest, and what the parent already records.

    `known` is read once, before the walk, and never again: it is both the
    register a resumed pass adopts from and the floor its writes may not go
    below. Re-reading it per child would read the walk's own partial write --
    the second index would find only the first child recorded, decide the
    slice it is on has none, and create a duplicate beside the one that
    exists.
    """

    plan: _SplitPlan
    known: tuple[int, ...]
    snapshot_ref: str
    resumed: bool

    # Whether no child of this generation exists that the register does not
    # name. True from the start of a walk nobody resumed -- no earlier attempt
    # could have created anything -- and set once this one has passed the
    # first UNRECORDED index: to have created the index after that, an earlier
    # attempt would have had to record this one, and it did not. Until then a
    # resumed walk cannot say it, which is what keeps a create-before-record
    # crash from being sealed over.
    orphans_ruled_out: list[bool] = field(default_factory=list)

    def past_the_unrecorded(self) -> None:
        """Say the first index no attempt had recorded has been answered."""
        self.orphans_ruled_out.append(True)

    @property
    def every_child_is_recorded(self) -> bool:
        """Whether the register names every child this generation made."""
        return not self.resumed or bool(self.orphans_ruled_out)

    def recorded_numbers(self) -> tuple[int, ...]:
        """The children this generation records once this step is durable.

        Monotonic on purpose. What the walk has placed so far, extended by
        whatever the previous pass recorded beyond it, so a crash in the
        middle of a resumed pass can never leave the parent knowing about
        fewer children than exist on GitHub.
        """
        placed = tuple(number for number, _ in self.plan.created)
        return placed + self.known[len(placed):]


def _sealed(context: _LateContext, walk: _ChildWalk) -> None:
    """Close the consumer ledger of a split a CANCELLATION stopped.

    Only where the register names every child that exists, as the cycle the
    seal is a fact about.
    Written once, and only over a record that does not already say it.
    """
    if not context.generation.cancelled:
        return
    if not walk.every_child_is_recorded:
        log.info(
            "issue=#%d was cancelled mid-split on a resumed walk; leaving "
            "its consumer ledger open, since a child an earlier attempt "
            "created and never recorded would not be on it",
            context.issue.number,
        )
        return
    cycle = context.generation.cycle_id
    if _state._ledger_is_sealed(
        context.state.get(_state._SPLIT_LEDGER_SEALED), cycle,
    ):
        return
    log.warning(
        "issue=#%d was cancelled with %d of %s children made; sealing cycle "
        "%d's consumer ledger, since the rest are children nothing will "
        "create",
        context.issue.number, len(walk.recorded_numbers()),
        context.state.get(_EXPECTED_CHILDREN), cycle,
    )
    context.state.set(_state._SPLIT_LEDGER_SEALED, cycle)
    _late_park_state._persist(context)


def _prepared(context: _LateContext, manifest: tuple) -> None:
    """Force this issue to be an umbrella, before a single child exists."""
    context.state.set(_EXPECTED_CHILDREN, len(manifest))
    context.state.set(_state._UMBRELLA, True)
    context.generation = replace(
        context.generation, phase=_late_phases.LatePhase.SPLITTING,
    )
    _late_park_state._persist(context)


def _recorded(
    context: _LateContext,
    walk: _ChildWalk,
    index: int,
    child_issue: Issue,
    child: dict,
) -> bool:
    """Record this child as a child, a consumer, and an obligation, at once."""
    walk.plan.record(index, child_issue.number, child)
    try:
        owed = context.generation.obligations.with_consumers(
            (child_issue.number,),
        ).with_resource(LateResource(
            kind=LateResourceKind.CHILD,
            target=str(child_issue.number),
            resource_state=LateResourceState.PENDING,
        ))
    except _formats.InvalidLateValue:
        log.exception(
            "issue=#%d cannot record child #%d on its ledgers",
            context.issue.number, child_issue.number,
        )
        _parked(context, f"child #{child_issue.number} ({child.get('title')!r})")
        return False
    recorded = walk.recorded_numbers()
    context.generation = replace(
        context.generation.with_split_children(recorded),
        obligations=owed, phase=_late_phases.LatePhase.SPLITTING,
    )
    # The stage's own list is written FROM the register rather than appended
    # to, so an earlier decomposition's children and dependency graph are
    # replaced by this generation's rather than left standing over them.
    context.state.set(_state._CHILDREN, list(recorded))
    context.state.set(_DEP_GRAPH, walk.plan.dep_graph or None)
    _late_park_state._persist(context)
    return True


def _seeded(
    context: _LateContext,
    walk: _ChildWalk,
    child_issue: Issue,
    child: dict,
) -> bool:
    """Give this child its parent link, its stamp, its ancestry, and its creation baseline.

    False is either of the two ways this child is the last one: a write that
    could not be made, which parks, and the cancellation a close latched
    inside the read earned, which is on the record already. Both stop the
    loop where it stands, and the cancellation has to -- reporting success
    would let the loop go on opening real issues against an ended cycle, and
    would leave the barriers behind it marking a cancellation that is already
    marked.

    The read and the write are made under the child's own writer claim. A
    claim this transaction cannot take, or a record admission refuses
    (`child_claims.ChildRefused`), is answered as the seed that could not be
    made: the same park, with nothing written to the child.
    """
    described = f"child #{child_issue.number} ({child.get('title')!r})"
    try:
        with _child_claims.held_child(context.gh, context.issue.number, child_issue.number) as held:
            if held:
                return _seed_child_state(context, walk, child_issue, child)
    except _child_claims.ChildRefused:
        _parked(context, _UNADMITTED_CHILD.format(described=described))
        return False
    except Exception:
        log.exception(
            "issue=#%d could not seed child #%d with its ancestry",
            context.issue.number, child_issue.number,
        )
        _parked(context, described)
        return False
    _parked(context, f"{described}, whose writer claim was refused,")
    return False


def _seed_child_state(
    context: _LateContext,
    walk: _ChildWalk,
    child_issue: Issue,
    child: dict,
) -> bool:
    """Add the parent link, the stamp, the ancestry, and the baseline to a child's state.

    The park an unattributed child took is cleared only by the write that
    first attributes it.

    The read is a request, so the poll can observe the close inside it -- and
    what stands immediately behind it is the one write this transaction makes
    to a child's OWN pinned comment. A cancelled cycle leaves every child that
    already exists entirely untouched, so the latch is asked between the two,
    and the answer travels back rather than stopping here: this is the LAST
    step of one child's turn, so a caller told it succeeded would open the
    next slice's issue against a cycle that has just ended.

    The reading is held to admission behind the latch, since a cycle the
    close ended owes even a child whose record is refused nothing but that
    cancellation. A refused one raises `child_claims.ChildRefused` before
    anything is added to it, and so does the write over a record a human's
    edit since then left admission to refuse.

    The baseline is the one hashed off the create's answer before the record
    was written, never one read off the child here, so an edit landing
    between the create and this reading is drift rather than the baseline.
    """
    reading = context.gh.read_pinned_state(child_issue)
    if _late_owner._latch_stops(context) is not None:
        log.warning(
            "issue=#%d was observed closed while child #%d was being read; "
            "writing nothing to it", context.issue.number, child_issue.number,
        )
        return False
    child_state = _child_claims.admitted_child(context.issue.number, child_issue, reading)
    if not child_state.get(_state._PARENT_NUMBER):
        child_state.set(_state._PARENT_NUMBER, context.issue.number)
        child_state.set(_state._AWAITING_HUMAN, False)
        child_state.set(_state._PARK_REASON, None)
    if child_state.get(_state._CREATED_AT) is None:
        child_state.set(_state._CREATED_AT, _usage._now_iso())
    _lineage.write_late_ancestry(
        child_state, _late_child_content._child_ancestry(context, child, walk.snapshot_ref),
    )
    _child_baseline.seed(child_state, walk.plan.baselines.get(child_issue.number))
    _child_claims.write_seed(context.gh, context.issue.number, child_issue, child_state)
    return True


def _parked(context: _LateContext, described: str) -> None:
    """Hand the issue back, naming the child that could not be established."""
    _late_outcome._emit_failure(context, LateFailure.CHILD_CREATE_FAILED)
    _late_parks._park(
        context,
        _CHILD_CREATE_PARK.format(child=described),
        reason=_late_park_state.PARK_CHILDREN_FAILED,
    )
