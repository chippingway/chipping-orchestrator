# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Create and seed ordinary split children, each recorded on its parent ahead of its seed.

What a seed carries, what of the parent's never descends, and what happens to a
child that could not be seeded are in
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing`.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import guards as _guards, usage as _usage
from orchestrator.workflow.late_split import lineage as _lineage
from orchestrator.workflow.late_split.ancestry import LateAncestry
from orchestrator.workflow.stages.decomposition import (
    child_baseline as _child_baseline,
    child_claims as _child_claims,
    state as _state,
)
from orchestrator.workflow.stages.decomposition.models import _SplitPlan
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")



def _child_initial_labels() -> list[str]:
    """Labels every split child is born with: only the initial `blocked`
    workflow label.
    """
    return [WorkflowLabel.BLOCKED]


def _write_child_pinned_state(
    gh: GitHubClient, new_issue: Issue, parent_number: int, ancestry: LateAncestry | None, baseline: str,
) -> None:
    """Seed a freshly-created child: the parent link, the creation stamp, the
    late ancestry its lineage owes it, if any, and the baseline its create
    answered.

    Read and added to rather than written fresh, under the claim the caller
    holds, since another poller may have pinned a record to it first. A record
    admission refuses, at that reading or at the write, raises
    `child_claims.ChildRefused` with nothing written.
    """
    child_state = _child_claims.admitted_child(parent_number, new_issue, gh.read_pinned_state(new_issue))
    _complete_seed(child_state, parent_number, ancestry, baseline)
    _child_claims.write_seed(gh, parent_number, new_issue, child_state)


def _complete_seed(
    child_state: PinnedState, parent_number: int, ancestry: LateAncestry | None, baseline: str | None,
) -> None:
    """Stage what a recorded child's seed lacks, and take off any park it wears.

    The parent link where the record does not name it, stamped as created now where
    nothing stamped it, the owed ancestry where the split or its repair names
    one, and the drift baseline where the caller holds the create's answer
    and the record carries none (`child_baseline.seed`). No walk releases a
    child of a parent still creating or recovering its split, so its park is
    taken for one that missing seed earned: the dispatcher's hold on a seed its
    receipt does not match, and the unattributed-child park a `blocked` tick
    takes on one with no parent link. Left standing past the write that answers
    it, either would meet the child at its implementer, which would wait on a
    reply nobody owes.
    """
    if not _state._links_to(child_state.get(_state._PARENT_NUMBER), parent_number):
        child_state.set(_state._PARENT_NUMBER, parent_number)
        if not child_state.get(_state._CREATED_AT):
            child_state.set(_state._CREATED_AT, _usage._now_iso())
    if ancestry is not None:
        _lineage.write_late_ancestry(child_state, ancestry)
    _child_baseline.seed(child_state, baseline)
    if child_state.carries(_pinned_keys.AWAITING_HUMAN) or child_state.carries(_pinned_keys.PARK_REASON):
        child_state.clear_park()


def _park_child_create_failure(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    idx: int,
    child: dict,
) -> None:
    log.exception(
        "issue=#%s could not create child %d (%r)",
        issue.number, idx, child.get("title"),
    )
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} could not create child issue index={idx} "
        f"({child.get('title')!r}); manual intervention needed (check "
        "orchestrator logs).",
        reason="child_create_failed",
    )
    gh.write_pinned_state(issue, state)


def _persist_created_child(
    gh: GitHubClient, issue: Issue, state: PinnedState, plan: _SplitPlan, child_number: int,
) -> None:
    state.set(_state._CHILDREN, [number for number, _ in plan.created])
    plan.lineage.protect(state, child_number)
    state.set("decomposed_at", _usage._now_iso())
    gh.write_pinned_state(issue, state)


def _seed_created_child(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    plan: _SplitPlan,
    new_issue: Issue,
) -> bool:
    """Seed the child this split just created, or park the parent naming it; False where it parks.

    Under the child's own writer claim, since the child is on GitHub, and
    dispatchable, from the moment the create returns. A refused claim is no
    failure, and neither is a record admission refuses, since what that needs
    is a human disposing of it rather than a park of this split's: the child is
    left on the plan as unseeded, for the split's recovery to seed.
    """
    _, child = plan.created[-1]
    try:
        with _child_claims.held_child(gh, issue.number, new_issue.number) as held:
            if held:
                _write_child_pinned_state(
                    gh, new_issue, issue.number, plan.lineage.child_ancestry(state, new_issue.number),
                    plan.baselines[new_issue.number],
                )
            else:
                plan.unseeded.append(new_issue.number)
    except _child_claims.ChildRefused:
        plan.unseeded.append(new_issue.number)
    except Exception:
        log.exception(
            "issue=#%s could not seed pinned state on child #%d",
            issue.number, new_issue.number,
        )
        _guards._park_awaiting_human(
            gh, issue, state,
            f"{config.HITL_MENTIONS} created child #{new_issue.number} "
            f"({child.get('title')!r}) but could not seed its pinned state "
            "with `parent_number` and any late lineage it inherits; manual "
            "intervention needed (seed them on the child or close it).",
            reason="child_seed_failed",
        )
        gh.write_pinned_state(issue, state)
        return False
    return True


def _create_planned_child(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    plan: _SplitPlan,
    idx: int,
) -> bool:
    child = plan.children_manifest[idx]
    try:
        new_issue = gh.create_child_issue(
            title=child["title"],
            body=child["body"],
            parent_number=issue.number,
            labels=_child_initial_labels(),
        )
    except Exception:  # noqa: BLE001 - the failed create is parked for a human, not raised through
        _park_child_create_failure(gh, issue, state, idx, child)
        return False
    plan.baselines[new_issue.number] = _child_baseline.at_creation(new_issue)
    plan.record(idx, new_issue.number, child)
    _persist_created_child(gh, issue, state, plan, new_issue.number)
    return _seed_created_child(gh, issue, state, plan, new_issue)
