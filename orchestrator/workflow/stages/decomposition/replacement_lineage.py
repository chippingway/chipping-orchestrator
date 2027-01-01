# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The late lineage an ordinary split seeds its children with, or the park when it cannot.

Which lineage that is, is `late_split/provenance.py`'s decision. What a child
is owed, when it is pointed at a snapshot, and which records and children are
refused are in `docs/workflow.md#the-size-gate-and-the-late-adjudication`
("What an ordinary re-decomposition holds its children to").
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, replace

from github.Issue import Issue

from orchestrator import config
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import guards as _guards
from orchestrator.workflow.late_split import (
    endings as _endings,
    entitlement as _entitlement,
    identity as _identity,
    keys as _keys,
    ledger_encoding as _ledger_encoding,
    lineage as _lineage,
    provenance as _provenance,
    state as _late_state,
)
from orchestrator.workflow.late_split.ancestry import LateAncestry
from orchestrator.workflow.late_split.models import MAX_LINEAGE_DEPTH
from orchestrator.workflow.stages.decomposition import late_child_content as _late_child_content, state as _state

log = logging.getLogger("orchestrator.workflow")

PARK_LINEAGE_UNPROVED = "replacement_lineage_unproved"

_NO_ADJUDICATION = "its late record keeps no cycle a child's ancestry could be correlated by"

_UNREADABLE_CHILD = "child #{child} carries a pinned comment that would not parse, so nothing it records can be checked"

_OTHER_PARENT = "child #{child} records `parent_number` {parent!r}, which is not this issue's number"

_UNPROMISED = (
    "child #{child} names in its title or body a snapshot this issue's split cannot keep for it -- one it does "
    "not hold, or another repository's copy of one"
)

_FOREIGN_SEED = (
    "child #{child} carries a late ancestry this split did not seed -- part of the group, a field its reader would "
    "drop, or another lineage"
)

# What a park says, one notice per thing that did not hold, because each
# asks a human for something different.
_LINEAGE_NOTICE = (
    "this issue's children cannot be seeded with the late lineage they inherit: {reason}. A child seeded "
    "without it would read as a fresh lineage at depth 0 and buy the split a generation past the bound, so none "
    "is created or started while that stands. Repair this issue's pinned record, or ask the decomposer not to "
    "split it."
)

_BOUND_NOTICE = (
    "this issue already sits at lineage depth {depth}, and no split may create a child past depth {bound}, so "
    "none of the children the decomposer proposed is created. Its work lands as one change: ask the decomposer "
    "not to split it."
)

_SNAPSHOT_NOTICE = (
    "the late lineage this issue's children inherit is proved, and the snapshot its own split preserved is not "
    "one a child can safely be promised: {reason}. Pointed at that ref, a child could lose it while it works; "
    "seeded without it, a child would give up work it may still be owed. So none is created or started while "
    "that stands. Repair this issue's late record so the snapshot reads as held or released, or ask the "
    "decomposer not to split it."
)

_BASE_NOTICE = (
    "the late lineage this issue's children inherit is proved, and the snapshot its own split holds for them is "
    "recorded with no base its candidate was cut against. A child pointed at it is told to read what that "
    "candidate adds as a diff from its base, and a diff from no base is read against whatever the child's checkout "
    "holds; seeded without it, a child would give up work it may still be owed. So none is created or started "
    "while that stands. Repair `late_base_sha` on this issue's late record, or ask the decomposer not to split it."
)

_CHILD_NOTICE = (
    "this issue's split recorded its children, and one of them is not a child it can say it seeded: {reason}. "
    "Starting it would run a child whose lineage, parent, or snapshot nothing vouches for, so no child of this "
    "split is started -- by a recovery's finalize or a later release -- while that stands. Repair or close that "
    "child."
)


@dataclass(frozen=True)
class SeedRepair:
    """What a recorded child's ancestry needs before it is finalized or released, or its refusal.

    The defaults are an ancestry that needs nothing: seeded as it was owed, or
    owed no lineage at all. An ancestry is the group to write, `protect` says
    the parent's consumer ledger has to record the child again before that
    group or any finalize lands, and a refusal is the notice saying why this
    child may not be finalized -- never beside either of the others.
    """

    ancestry: LateAncestry | None = None
    protect: bool = False
    refusal: str | None = None


@dataclass(frozen=True)
class ReplacementLineage:
    """What one ordinary split seeds its children with.

    The defaults are the ordinary issue, whose children carry no late lineage.
    An ancestry is the lineage every child is born into,
    with no pointer on it; a snapshot is the one this issue's own split holds
    and may protect, beside the reuse instructions appended to the body of a
    child pointed at it -- see `born_under`; and a refusal is the notice its
    park posts saying why no child may be seeded -- never beside either.
    """

    ancestry: LateAncestry | None = None
    snapshot: _entitlement.SnapshotEntitlement | None = None
    instructions: str = ""
    refusal: str | None = None

    @classmethod
    def unproved(cls, reason: str | None) -> ReplacementLineage:
        """The ordinary issue's lineage where `reason` is None, else a refusal quoting it."""
        if reason is None:
            return cls()
        return cls(refusal=_LINEAGE_NOTICE.format(reason=reason))

    @classmethod
    def born_under(
        cls,
        ancestry: LateAncestry,
        held: _entitlement.SnapshotEntitlement | None,
        base_sha: str,
        spec: config.RepoSpec,
    ) -> ReplacementLineage:
        """The lineage `ancestry` names, pointed at `held` only where this issue's ledger keeps it.

        Held to the exact identity the child's ancestry names, owner included,
        because that is what every later reading of the pointer mints the ref
        from and whose ledger it asks: a pointer at another split's ref would
        name a consumer ledger this issue never wrote a child onto. `base_sha`
        is what that split's candidate was cut against, and the instructions
        name the candidate's change as the range from it -- so a record
        keeping none beside a snapshot it could point at is refused.
        """
        if held is None:
            return cls(ancestry=ancestry)
        named = (ancestry.parent_issue, ancestry.cycle_id, ancestry.generation)
        if (held.owner_issue, held.cycle_id, held.generation) != named:
            return cls(ancestry=ancestry)
        if not base_sha:
            return cls(refusal=_BASE_NOTICE)
        kept = cls(ancestry=ancestry, snapshot=held)
        return replace(kept, instructions=_late_child_content._reuse_block(spec, kept.pointed(), base_sha))

    @property
    def told(self) -> frozenset[str]:
        """Every name a child's title or body may give a snapshot: the ones its instructions give it.

        Read back through the reader a child's own text is held to, so the
        two can never disagree about a spelling: the ref on the remote and
        this repository's mirror of it. A lineage pointing at nothing permits none.
        """
        return _late_child_content._named_snapshots(self.instructions)

    def pointed(self) -> LateAncestry | None:
        """The lineage with the pointer a protected child carries, or None where none is owed."""
        if self.ancestry is None or self.snapshot is None:
            return None
        return replace(
            self.ancestry,
            snapshot_ref=self.snapshot.snapshot_ref,
            snapshot_sha=self.snapshot.snapshot_sha,
            mirror_first=self.snapshot.mirror_first,
        )

    def protect(self, state: PinnedState, child_number: int) -> None:
        """Stage one child on the consumer ledger of the snapshot it is owed, where it is owed one.

        Only that ledger's key is set, so nothing else of the
        late record is rewritten through a reader that would normalize it.
        """
        if self.snapshot is None:
            return
        recorded = _late_state.read_late_generation(state).obligations
        owed = recorded.with_consumers((child_number,))
        state.set(_keys.CONSUMERS, _ledger_encoding.ledger_fields(owed)[_keys.CONSUMERS])

    def child_ancestry(self, state: PinnedState, child_number: int) -> LateAncestry | None:
        """The ancestry the ledger, as it stands, lets one child carry.

        The pointer rides only on a child the consumer ledger names.
        """
        pointed = self.pointed()
        consumers = _late_state.read_late_generation(state).obligations.consumers
        if pointed is None or child_number not in consumers:
            return self.ancestry
        return pointed

    def repair(
        self,
        state: PinnedState,
        parent: int,
        child_number: int,
        child_state: PinnedState,
        instructed: frozenset[str],
    ) -> SeedRepair:
        """What a recovered split of `parent` does with one recorded child's ancestry.

        A child this split cannot recognize as its own (`_unrecognized`) is
        refused; `instructed`, every snapshot ref its title and body name, can
        only refuse. `protect` asks a child owed the pointer back onto a ledger
        that lost it. Owed no pointer, one still carried is dropped with the
        ordering stamp, which is a claim about that ref; a stamp
        standing alone, what the child's own guard leaves when it drops a
        pointer, names no ref and is left as it is.
        """
        pointed = self.pointed()
        owed = self.ancestry if pointed is None else pointed
        refusal = _unrecognized(
            child_state,
            owed or LateAncestry(),
            parent,
            child_number,
            promised=instructed <= self.told,
        )
        if refusal is not None:
            return SeedRepair(refusal=_CHILD_NOTICE.format(reason=refusal))
        if owed is None:
            return SeedRepair()
        # Owed the pointer, and the ledger lost the slot that protects it.
        protect = self.child_ancestry(state, child_number) != owed
        if not any(child_state.carries(key) for key in _lineage.LATE_ANCESTRY_KEYS):
            return SeedRepair(ancestry=owed, protect=protect)
        recorded = _lineage.read_late_ancestry(child_state)
        if (recorded.snapshot_ref, recorded.snapshot_sha) == (owed.snapshot_ref, owed.snapshot_sha):
            return SeedRepair(protect=protect)
        return SeedRepair(ancestry=owed, protect=protect)


def read_replacement_lineage(state: PinnedState, issue: Issue, spec: config.RepoSpec) -> ReplacementLineage:
    """Decide what this issue's children are seeded with, or why they may not be.

    Read off the record the tick already holds, so it costs no request. Each
    refusal is the notice its park posts.
    """
    provenance = _provenance.read_provenance(state, issue.number, issue.body)
    if not provenance.is_inherited:
        return ReplacementLineage.unproved(provenance.refusal)
    try:
        depth = _identity.child_lineage_depth(provenance.lineage_depth)
    except _identity.LineageDepthExceeded:
        return ReplacementLineage(refusal=_BOUND_NOTICE.format(
            depth=provenance.lineage_depth, bound=MAX_LINEAGE_DEPTH,
        ))
    adjudication = _adjudication_of(state)
    if adjudication is None:
        return ReplacementLineage.unproved(_NO_ADJUDICATION)
    generation = _late_state.read_late_generation(state)
    unsettled = _entitlement.unsettled_snapshot(generation, issue.number)
    if unsettled is not None:
        return ReplacementLineage(refusal=_SNAPSHOT_NOTICE.format(reason=unsettled))
    return ReplacementLineage.born_under(LateAncestry(
        root_issue=provenance.root_issue,
        lineage_depth=depth,
        parent_issue=issue.number,
        cycle_id=adjudication[0],
        generation=adjudication[1],
    ), provenance.snapshot, generation.base_sha, spec)


def park_unproved(gh: GitHubClient, issue: Issue, state: PinnedState, notice: str) -> None:
    """Hand the issue to a human over `notice`."""
    log.warning(
        "issue=#%s runs nothing until its lineage is proved: %s", issue.number, notice,
    )
    _guards._park_awaiting_human(
        gh, issue, state, f"{config.HITL_MENTIONS} {notice}", reason=PARK_LINEAGE_UNPROVED,
    )
    gh.write_pinned_state(issue, state)


def _adjudication_of(state: PinnedState) -> tuple[int, int] | None:
    """The cycle and generation a child's ancestry is correlated by, or None.

    The parent's own cycle wherever its record keeps one, then the one its own
    ancestry names, then the one a retirement dropped, at generation 0. Only
    the first names a ref this issue minted, so neither of the others is
    written beside a pointer -- see `ReplacementLineage.born_under`.
    """
    generation = _late_state.read_late_generation(state)
    if generation.is_present:
        return generation.cycle_id, generation.generation
    ancestry = _lineage.read_late_ancestry(state)
    if ancestry.is_present:
        return ancestry.cycle_id, ancestry.generation
    retired = _endings.read_retired_cycle(state)
    return (retired, 0) if retired else None


def _unrecognized(
    child_state: PinnedState, owed: LateAncestry, parent: int, child_number: int, *, promised: bool,
) -> str | None:
    """Why a recorded child of `parent` is not one this split can say it seeded, or None.

    A pinned comment that would not parse is refused before anything is read off
    it. A child whose text names a snapshot this split cannot keep for it is not
    `promised`. Only a link the comment does not carry at all is
    the one a crash deferred. And an ancestry has to be the whole group,
    written back exactly as the comment carries it -- a field its reader would
    drop, a `null`, or a key it answers with its empty value comes back
    different -- naming the lineage it was `owed`, its pointer aside; a child
    of a split outside any lineage is owed the empty ancestry, which no group
    names, so any of the group on it is one this split never wrote. A child
    carrying none of the group is recognized: it reads as the seed a crash
    deferred, or as all such a split ever seeds.
    """
    if not child_state.parsed:
        return _UNREADABLE_CHILD.format(child=child_number)
    if not promised:
        return _UNPROMISED.format(child=child_number)
    linked = child_state.get(_state._PARENT_NUMBER)
    if child_state.carries(_state._PARENT_NUMBER) and not _state._links_to(linked, parent):
        return _OTHER_PARENT.format(child=child_number, parent=linked)
    if not any(child_state.carries(key) for key in _lineage.LATE_ANCESTRY_KEYS):
        return None
    recorded = _lineage.read_late_ancestry(child_state)
    rewritten = PinnedState()
    _lineage.write_late_ancestry(rewritten, recorded)
    carried = {
        key: child_state.get(key)
        for key in _lineage.LATE_ANCESTRY_KEYS
        if child_state.carries(key)
    }
    owned = recorded.is_present and _unpointed(recorded) == _unpointed(owed)
    return None if owned and carried == rewritten.state_data else _FOREIGN_SEED.format(child=child_number)


def _unpointed(ancestry: LateAncestry) -> LateAncestry:
    """What places an ancestry in a lineage: everything but the pointer and its ordering stamp."""
    return replace(ancestry, snapshot_ref="", snapshot_sha="", mirror_first=False)
