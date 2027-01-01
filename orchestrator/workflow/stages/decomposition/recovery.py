# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a tick that died mid-split left behind, and what the next one may do.

Recovery never respawns the decomposer over a split it recovers: a second manifest would not
reproduce the first, so the children it creates would land beside the orphans rather than instead
of them. What the split's markers prove, which child is adopted or repaired, and what parks or
holds instead is step 3 of `docs/state-machine.md#_handle_decomposing-label-workflowdecomposing`
("`_handle_decomposing`").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import guards as _guards
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.stages.decomposition import (
    child_claims as _child_claims,
    drift as _drift,
    late_relabel as _late_relabel,
    replacement_lineage as _replacement_lineage,
    split_receipts as _split_receipts,
    split_repair as _split_repair,
    split_summary as _split_summary,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

# The marker every body carries, so the walk for one answers every issue this
# orchestrator's account opened -- by author, the one thing about an issue no
# edit removes -- or, on a client with no login of its own, every issue.
_EVERY_BODY = ""


def _park_incomplete_decomposition(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    expected,
    adoption: _split_receipts.Adoption,
) -> None:
    stranded = "" if adoption.stranded is None else f"; {adoption.stranded}"
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} decomposition crashed mid-way: "
        f"{len(adoption.children)} of {expected} children recorded{stranded} "
        "(an orphan child issue may exist on GitHub if the crash landed "
        "between `create_child_issue` returning and the parent state write "
        "of a split whose children carry no receipt); manual intervention "
        "needed (close any partial children and re-decompose, or finish "
        "creating the missing ones).",
        reason="decomposition_crash",
    )
    gh.write_pinned_state(issue, state)


def _parked_uncounted(gh: GitHubClient, issue: Issue, state: PinnedState, expected, children) -> bool:
    """Park a split whose markers carry no whole count for its register; whether it did."""
    if _pinned_values.whole_number(expected):
        return False
    recorded = _state._issue_ref_list(children) if isinstance(children, list) and children else "none"
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} decomposition's split record carries no whole "
        f"`expected_children_count` (children recorded: {recorded}), so nothing "
        "says whether the split finished; manual intervention needed (close "
        "any partial children and re-decompose, or record the count the split "
        "was made with).",
        reason="decomposition_crash",
    )
    gh.write_pinned_state(issue, state)
    return True


def _repair_recovered_child(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    child_number,
    lineage: _replacement_lineage.ReplacementLineage,
) -> bool:
    """Repair one recorded child under its own writer claim; whether the recovery may go on past it.

    A child another poller on this host is writing, or whose record admission refuses
    (`child_claims.ChildRefused`), stops the recovery with nothing parked. A repair that fails any
    other way, or a child refused as not this split's own, parks.
    """
    try:
        with _child_claims.held_child(gh, issue.number, child_number) as held:
            if not held:
                return False
            refusal = _split_repair._seed_orphan_child_state(gh, issue, state, child_number, lineage)
    except _child_claims.ChildRefused:
        return False
    except Exception:
        log.exception(
            "issue=#%s could not repair orphan child #%s during "
            "decomposition recovery", issue.number, child_number,
        )
        _guards._park_awaiting_human(
            gh, issue, state,
            f"{config.HITL_MENTIONS} could not repair child #{child_number} "
            "during decomposition recovery (seed `parent_number`, and any "
            "late lineage it inherits, on its pinned state); manual "
            "intervention needed (check orchestrator logs).",
            reason="child_seed_failed",
        )
        gh.write_pinned_state(issue, state)
        return False
    if refusal is not None:
        _replacement_lineage.park_unproved(gh, issue, state, refusal)
        return False
    return True


def _repair_recovered_children(
    gh: GitHubClient, spec: config.RepoSpec, issue: Issue, state: PinnedState, children: list,
) -> bool:
    """Repair the recorded children in order, up to the first that stops it; whether none did.

    The lineage is asked before any child is touched, because a repair that
    seeded some children and then refused the rest would leave a split half
    one lineage and half none -- and the park that refusal takes is what keeps
    all of them from being finalized into the walk that starts them. The
    children seeded ahead of one that stops the walk carry exactly what they
    were owed.
    """
    lineage = _replacement_lineage.read_replacement_lineage(state, issue, spec)
    if lineage.refusal is not None:
        _replacement_lineage.park_unproved(gh, issue, state, lineage.refusal)
        return False
    return all(
        _repair_recovered_child(gh, issue, state, child_number, lineage)
        for child_number in children
    )


def _markers_not_ours(issue: Issue, state: PinnedState) -> bool:
    """Whether these split markers belong to another owner's decision.

    A human's, once the issue is parked awaiting one, or the late split
    transaction's, for as long as its generation is live.
    """
    if _late_relabel._adjudication_is_live(
        _late_state.read_late_generation(state),
    ):
        log.info(
            "issue=#%s carries a live oversized candidate; leaving its split "
            "markers to the late transaction that wrote them",
            issue.number,
        )
        return True
    return bool(state.get(_pinned_keys.AWAITING_HUMAN))


def _release_an_empty_split(gh: GitHubClient, issue: Issue, state: PinnedState) -> None:
    """Forget a split nothing says created a child, so a reply to the park over it reaches the decomposer.

    Released only where every reading that could show a child shows none, which is evidence of
    absence rather than proof; any sign of one leaves the split to its human (`_markers_not_ours`).
    In memory only: the tick's next whole-state write carries the release, and the tick behind one
    that ended ahead of such a write asks again.
    """
    attempt = state.get(_state._SPLIT_ATTEMPT)
    counted = (
        not state.get(_state._CHILDREN)
        and _pinned_values.whole_number(state.get(_pinned_keys.EXPECTED_CHILDREN_COUNT))
    )
    minted = isinstance(attempt, str) and _split_receipts._ATTEMPT.fullmatch(attempt) is not None
    if not (counted and minted) or _late_relabel._adjudication_is_live(_late_state.read_late_generation(state)):
        return
    this_split = f"{_split_receipts._RECEIPT}issue={issue.number}:attempt={attempt}:"
    bodies = [
        seen.body or ""
        for seen in gh.find_issues_carrying(_EVERY_BODY) if seen.number > issue.number
    ]
    if all(_split_receipts.final_receipt(body) and this_split not in body for body in bodies):
        log.info(
            "issue=#%s its parked split shows no child anywhere; releasing it to the reply that answers the park",
            issue.number,
        )
        _drift._drop_split(state)


def _recover_stale_manifest(
    gh: GitHubClient, spec: config.RepoSpec, issue: Issue, state: PinnedState
) -> bool:
    """Finish a split its markers show begun, or hold or park it.

    True where either split marker stands, and the caller must return; False where neither does.
    """
    expected_raw = state.get(_pinned_keys.EXPECTED_CHILDREN_COUNT)
    children_recorded = state.get(_state._CHILDREN) or []
    if expected_raw is None and not children_recorded:
        return False
    if _markers_not_ours(issue, state) or _parked_uncounted(gh, issue, state, expected_raw, children_recorded):
        return True
    if len(children_recorded) < expected_raw:
        adoption = _split_receipts.adopt_unrecorded(gh, spec, issue, state, children_recorded)
        if adoption.stranded is not None or len(adoption.children) < expected_raw:
            _park_incomplete_decomposition(gh, issue, state, expected_raw, adoption)
            return True
        children_recorded = adoption.children
    # A whole register proves no seed, since a child is recorded ahead of its seed. Repaired
    # ahead of the label flip, because the walk the parent then waits on parks it over a child it
    # would release that lacks its seed (`activation.entitlement_lapsed`), and releases none.
    if not _repair_recovered_children(gh, spec, issue, state, children_recorded):
        return True
    finalize_label = _split_summary.recovered(gh, issue, state, children_recorded)
    gh.set_workflow_label(issue, finalize_label)
    gh.write_pinned_state(issue, state)
    return True
