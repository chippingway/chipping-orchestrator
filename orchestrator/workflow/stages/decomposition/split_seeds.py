# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The dispatch hold on a split's child whose seed is not the one its receipt says it was owed.

Where the hold stands, why it stands there, and what lifts it are in
`docs/state-machine.md#stage-handlers` ("The seed hold"). What a seed has to
carry, and what of it a restart keeps, is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What an ordinary
re-decomposition holds its children to").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.git.snapshots import namespace as _snapshot_namespace
from orchestrator.github.client import GitHubClient
from orchestrator.github.comments import authored_by_us
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.late_split import lineage as _lineage
from orchestrator.workflow.late_split.ancestry import LateAncestry
from orchestrator.workflow.stages.decomposition import (
    replacement_lineage as _replacement_lineage,
    split_receipts as _split_receipts,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# The labels whose handlers run nothing, which the hold leaves to them.
_ENDED = frozenset((WorkflowLabel.DONE, WorkflowLabel.REJECTED))

_UNSEEDED = (
    "this issue was created by the split of #{parent}, and its pinned record is not the seed that split owes it: "
    "{lapse}. Decomposed or implemented like that, it would read as an issue no split made, or as one at another "
    "place in its lineage, and start whatever it creates there -- so it is held under every label and runs "
    "nothing while that stands. Let #{parent}'s recovery seed it, or write `parent_number` and the late lineage "
    "the receipt in this issue's body names onto its pinned record by hand."
)

_UNLINKED = "it carries no `parent_number` naming #{parent}"

_MISSING = "it carries none of the late lineage that split owes it"

_FOREIGN_POINTER = "its late ancestry points at `{ref}`, which is not the snapshot that split preserved"

_HALF_POINTER = (
    "its late ancestry carries half a snapshot pointer -- a ref without its commit, or a commit without its ref"
)

_DUPLICATED = "child #{child} is not recorded exactly once in this split's register"

_MISSTAMPED = (
    "child #{child} carries a receipt that is not the one this split stamped for its slice -- another split's, "
    "another slice's, or one owing a lineage this split does not owe it"
)

# The part of a child's seed the receipt in its body holds its record to.
_SEED_KEYS = (_state._PARENT_NUMBER, *_lineage.LATE_ANCESTRY_KEYS)


def holds_unseeded(gh: GitHubClient, issue: Issue, label: str | None, state: PinnedState) -> bool:
    """Whether this issue is a split's child whose seed is not what it was owed, held rather than dispatched.

    False under a terminal label (`_ENDED`). A held child is parked only where
    no park stands on it yet, and one whose pinned comment will not parse is
    held with nothing written.
    """
    owed = None if label in _ENDED else _owed(gh, issue)
    if owed is None:
        return False
    if not state.parsed:
        log.error(
            "issue=#%s carries a receipt of #%s's split and a pinned comment that will not parse; "
            "holding it with nothing written over that comment", issue.number, owed.parent_issue,
        )
        return True
    lapse = _lapse(state, owed, issue.number)
    if lapse is None:
        return False
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        notice = _UNSEEDED.format(parent=owed.parent_issue, lapse=lapse)
        _replacement_lineage.park_unproved(gh, issue, state, notice)
    return True


def carried_seed(gh: GitHubClient, issue: Issue, state: PinnedState) -> dict[str, object]:
    """The seed fields a split's receipted child carries, kept across a restart; none for any other issue.

    Kept exactly as carried, the pointer the reuse guard reads included.
    """
    if _owed(gh, issue) is None:
        return {}
    return {key: state.get(key) for key in _SEED_KEYS if state.carries(key)}


def stamp_lapse(
    gh: GitHubClient, parent: Issue, state: PinnedState, child: Issue, owed: LateAncestry | None,
) -> str | None:
    """Why a recorded child of `parent` is not the slice its receipt says it is, as a refusal notice; or None.

    The register has to name it once, and its last whole receipt has to be the
    one stamped for that slot under the recorded attempt and `owed`. A child
    `_owed` reads no receipt off is asked about the register alone.
    """
    register = state.get(_state._CHILDREN) or []
    if register.count(child.number) != 1:
        return _replacement_lineage._CHILD_NOTICE.format(reason=_DUPLICATED.format(child=child.number))
    attempt = state.get(_state._SPLIT_ATTEMPT)
    stamped = None
    if isinstance(attempt, str):
        stamped = _split_receipts.receipt(parent.number, attempt, register.index(child.number), owed)
    if _owed(gh, child) is None:
        return None
    if _split_receipts.final_receipt(child.body) == stamped:
        return None
    return _replacement_lineage._CHILD_NOTICE.format(reason=_MISSTAMPED.format(child=child.number))


def owed_by(body: object) -> LateAncestry | None:
    """The lineage the last whole receipt in a body says its split owed, or None where it carries none.

    Its `parent_issue` is the parent that receipt names; a split that owed no
    lineage answers that parent and nothing else, which `is_present` reads
    as no lineage at all.
    """
    read = _split_receipts._RECEIPT_READING.fullmatch(_split_receipts.final_receipt(body))
    if read is None:
        return None
    parent = int(read["parent"])
    if read["root"] is None:
        return LateAncestry(parent_issue=parent)
    return LateAncestry(
        root_issue=int(read["root"]),
        lineage_depth=int(read["depth"]),
        parent_issue=parent,
        cycle_id=int(read["cycle"]),
        generation=int(read["generation"]),
    )


def _owed(gh: GitHubClient, issue: Issue) -> LateAncestry | None:
    """What `owed_by` reads off its body, or None where this orchestrator did not open the issue."""
    if not authored_by_us(issue, bot_login=gh.bot_login):
        return None
    return owed_by(getattr(issue, "body", None))


def _lapse(state: PinnedState, owed: LateAncestry, number: int) -> str | None:
    """Why this child's seed is not the one `owed` describes, or None where it is.

    The recognition a recovery and a release hold a recorded child to, less the
    snapshots its text names, with the parent link required rather than left
    for a recovery to backfill -- nothing here writes one -- and with a lineage
    owed required to be there.
    """
    if not _state._links_to(state.get(_state._PARENT_NUMBER), owed.parent_issue):
        return _UNLINKED.format(parent=owed.parent_issue)
    carried = any(state.carries(key) for key in _lineage.LATE_ANCESTRY_KEYS)
    if owed.is_present and not carried:
        return _MISSING
    unrecognized = _replacement_lineage._unrecognized(
        state, owed if owed.is_present else LateAncestry(), owed.parent_issue, number, promised=True,
    )
    return unrecognized or _pointer_lapse(state, owed)


def _pointer_lapse(state: PinnedState, owed: LateAncestry) -> str | None:
    """Why a recognized seed's pointer is half of one, or names a ref not its split's, or None.

    Only a seed owed a lineage reaches here carrying any of the group, and the
    one ref that lineage could point at is the one its identity mints. The ref
    and its commit stand or go together (`LateAncestry.has_snapshot`). Which
    commit it names is not compared: no receipt records one.
    """
    recorded = _lineage.read_late_ancestry(state)
    pair = (recorded.snapshot_ref, recorded.snapshot_sha)
    if not any(pair):
        return None
    if not all(pair):
        return _HALF_POINTER
    kept = _snapshot_namespace.snapshot_ref(
        issue_number=owed.parent_issue, cycle_id=owed.cycle_id, generation=owed.generation,
    )
    return None if recorded.snapshot_ref == kept else _FOREIGN_POINTER.format(ref=recorded.snapshot_ref)
