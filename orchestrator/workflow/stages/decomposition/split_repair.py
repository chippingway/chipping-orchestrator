# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The seed a recovered split writes onto one recorded child.

The child's writer claim is its caller's to hold. What a recorded child is
owed, and which one is refused, is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What an ordinary
re-decomposition holds its children to").
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.stages.decomposition import (
    child_claims as _child_claims,
    child_creation as _child_creation,
    late_child_content as _late_child_content,
    replacement_lineage as _replacement_lineage,
    split_seeds as _split_seeds,
    state as _state,
)


def _seed_orphan_child_state(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    child_number,
    lineage: _replacement_lineage.ReplacementLineage,
) -> str | None:
    """Backfill `parent_number` (and creation stamp) and the owed ancestry on
    an orphan child, lifting, in the same write, any park it wears. A child
    that needs neither is written nothing.

    Answers why this child may not be finalized, or None where it may.
    It is held to the parent's record before anything is written -- the
    recognition `ReplacementLineage.repair` applies, and the receipt stamped
    for its slot (`split_seeds.stamp_lapse`) -- and a child refused keeps
    exactly what it carried. One owed the snapshot and missing from the
    consumer ledger is put back on it by a parent write ahead of its seed
    and of the finalize that would let anything start it. A child whose own
    record admission refuses raises `child_claims.ChildRefused` with nothing
    written to it: at its reading, ahead of all of that, or at its write.
    Its drift baseline is left exactly as the record carries it, or missing.
    """
    child_issue = gh.get_issue(int(child_number))
    child_state = _child_claims.admitted_child(issue.number, child_issue, gh.read_pinned_state(child_issue))
    seed = lineage.repair(
        state, issue.number, int(child_number), child_state,
        _late_child_content._named_snapshots(getattr(child_issue, "title", None), getattr(child_issue, "body", None)),
    )
    refusal = seed.refusal or _split_seeds.stamp_lapse(gh, issue, state, child_issue, lineage.ancestry)
    if refusal is not None:
        return refusal
    if seed.protect:
        lineage.protect(state, int(child_number))
        gh.write_pinned_state(issue, state)
    attributed = _state._links_to(child_state.get(_state._PARENT_NUMBER), issue.number)
    if attributed and seed.ancestry is None:
        return None
    _child_creation._complete_seed(child_state, issue.number, seed.ancestry, baseline=None)
    _child_claims.write_seed(gh, issue.number, child_issue, child_state)
    return None
