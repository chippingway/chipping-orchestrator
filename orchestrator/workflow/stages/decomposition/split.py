# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Prepare ordinary split plans, create their children, and publish the parent summary.

What each step writes, what parks it with no child created, and what a split
that had to leave a child unseeded withholds for its recovery are in
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing`.
"""
from __future__ import annotations

import logging
from dataclasses import replace

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github import pinned_refusal as _pinned_refusal
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.stages.decomposition import (
    activation as _activation,
    child_creation as _child_creation,
    late_child_content as _late_child_content,
    replacement_lineage as _replacement_lineage,
    split_receipts as _split_receipts,
    split_summary as _split_summary,
    state as _state,
)
from orchestrator.workflow.stages.decomposition.models import _SplitPlan

log = logging.getLogger("orchestrator.workflow")

# The parts of a declared slice its child's implementer reads.
_DECLARED = ("title", "body")

_UNSUPPORTED_REUSE = (
    "the decomposer's slice {index} ({title!r}) names a snapshot its child would not be kept: `{ref}`. A "
    "child's implementer reads its body, and the one snapshot kept for a child is the one this split records it "
    "as a consumer of -- which its own instructions, appended below the slice, already name. So no child is "
    "created while a slice points at any other. Ask the decomposer to leave snapshot refs out of its slices."
)


def _prepare_split_plan(
    gh: GitHubClient, issue: Issue, state: PinnedState, plan: _SplitPlan,
) -> None:
    state.set(_pinned_keys.EXPECTED_CHILDREN_COUNT, len(plan.children_manifest))
    state.set(_state._UMBRELLA, plan.is_umbrella)
    state.set(_state._SPLIT_ATTEMPT, plan.attempt)
    state.set(_state._SPLIT_RATIONALE, plan.rationale)
    dependencies = plan.declared_dependencies()
    if dependencies:
        state.set("dep_graph", dependencies)
    gh.write_pinned_state(issue, state)


def _planned(
    issue_number: int, lineage: _replacement_lineage.ReplacementLineage, parsed: dict,
) -> _SplitPlan:
    """The plan for this manifest under a fresh attempt, each child `split_receipts.stamped`."""
    attempt = _split_receipts.mint_attempt()
    children = _split_receipts.stamped(parsed[_state._CHILDREN], issue_number, attempt, lineage)
    plan = _SplitPlan.start(children, bool(parsed.get(_state._UMBRELLA)), lineage)
    return replace(plan, attempt=attempt, rationale=_state._split_rationale_text(parsed.get("rationale")))


def _unsupported_reuse(lineage: _replacement_lineage.ReplacementLineage, parsed: dict) -> str | None:
    """The park notice for the first slice naming a snapshot its child would not be kept, or None.

    The names a child is kept are `ReplacementLineage.told`.
    """
    for index, child in enumerate(parsed[_state._CHILDREN]):
        foreign = _late_child_content._named_snapshots(*map(child.get, _DECLARED)) - lineage.told
        if foreign:
            return _UNSUPPORTED_REUSE.format(index=index, title=child["title"], ref=min(foreign))
    return None


def _create_child_issues(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState, parsed: dict,
) -> _SplitPlan | None:
    """Crash-safe child issue creation loop for a `split` manifest.

    Returns the populated split plan on success, or None (caller must return):
    when the lineage is refused, a slice names a snapshot its child would not
    be kept, or a create/seed step fails, each of which parks the parent, or
    when a child was left unseeded for the recovery to finish.

    The markers are written BEFORE any child is created, and each child's number
    right behind its create: a SIGKILL between a create and that write is
    unavoidable, and its worst case is an orphan child the recovery looks for by
    its receipt -- not a duplicate child created by a decomposer respawn. A
    child left unseeded does not stop the loop, since the manifest is not kept
    for anything to create the rest from later.
    """
    lineage = _replacement_lineage.read_replacement_lineage(state, issue, spec)
    refusal = lineage.refusal or _unsupported_reuse(lineage, parsed)
    if refusal is not None:
        _replacement_lineage.park_unproved(gh, issue, state, refusal)
        return None
    plan = _planned(issue.number, lineage, parsed)
    _prepare_split_plan(gh, issue, state, plan)
    for idx, _child in enumerate(plan.children_manifest):
        if not _child_creation._create_planned_child(gh, issue, state, plan, idx):
            return None
    if plan.unseeded:
        log.info(
            "issue=#%s leaving its split to recovery: %s could not be seeded -- held by another poller on "
            "this host, or carrying a pinned record admission refuses",
            issue.number, _state._issue_ref_list(plan.unseeded),
        )
        return None
    return plan


def _activate_initial_split_children(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    plan: _SplitPlan,
) -> None:
    """Release the children with no dependency, through the walk the parent's polls run.

    Best-effort: a failure is logged and left to the parent's next dependency
    poll, save a `RecordRefused`, which propagates.
    """
    children = [number for number, _ in plan.created]
    try:
        _activation._activate_created_children(gh, spec, issue, state, children)
    except _pinned_refusal.RecordRefused:
        raise
    except Exception:
        log.exception(
            "issue=#%s could not release its new children; the parent's dependency walk will retry on its next poll",
            issue.number,
        )


def _finalize_split(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState, plan: _SplitPlan,
) -> None:
    """Post the split summary, flip the parent label, and activate children.

    Activation only runs AFTER the label flip and the parent-state write behind
    it, so a crash here cannot leave a runnable orphan child against a
    `decomposing`-labeled parent.
    """
    created = [(number, child["title"]) for number, child in plan.created]
    final_label = _split_summary.announced(gh, issue, state, created, plan.attempt)
    gh.set_workflow_label(issue, final_label)
    gh.write_pinned_state(issue, state)
    _activate_initial_split_children(gh, spec, issue, state, plan)
