# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Publish late-split forward links and word cycle-bound supersession notices.

A thread receipt recovers an announcement whose pinned write was lost.
Every notice retains the exact snapshot, candidate, and ordered children.
How each is said exactly once, and why its receipt is scoped, is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a cleared
split actually does").
"""
from __future__ import annotations

from dataclasses import replace

from orchestrator.workflow.engine import comments as _comments, usage as _usage
from orchestrator.workflow.late_split import (
    phases as _late_phases,
)
from orchestrator.workflow.late_split.models import (
    LateGeneration,
)
from orchestrator.workflow.stages.decomposition import (
    late_park_state as _late_park_state,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.decomposition.models import _SplitPlan

_DECOMPOSED_AT = "decomposed_at"


# Stamped on the two comments this transaction owes, so a retry recognizes one
# it posted even when the write that was supposed to record it never landed.
# Both are scoped to the exact adjudication.
_SUPERSESSION_MARKER = (
    "<!--orchestrator-late-supersession:issue={issue}"
    ":cycle={cycle}:generation={generation}-->"
)


_FORWARD_LINK_MARKER = (
    "<!--orchestrator-late-split:cycle={cycle}:generation={generation}-->"
)


_FORWARD_LINKS = (
    ":scissors: the late decomposer read the committed candidate `{sha}` as "
    "{count} separable changes, so this issue becomes an umbrella and the "
    "work is handed to its children:\n\n{children}\n\nThe committed work is "
    "preserved on the immutable ref `{ref}` at `{sha}`; each child reuses the "
    "part of it their own scope covers. This issue has no implementation of "
    "its own and closes once every child resolves.\n\n{marker}"
)


_SUPERSESSION_NOTICE = (
    ":scissors: **Superseded.** The committed implementation for issue "
    "#{parent} was adjudicated as {count} separable changes, so this pull "
    "request is closed without merging and issue #{parent} is now an "
    "umbrella.\n\nThe work it carried is preserved on the immutable ref "
    "`{ref}` at `{sha}` -- nothing is lost, and each child reuses the part of "
    "it their scope covers:\n\n{children}\n\n{marker}"
)


def _announced(
    context: _LateContext, plan: _SplitPlan, snapshot_ref: str,
) -> None:
    """Say on the parent what it became, exactly once.

    Gated on the generation's `links_announced` flag and, only where it is
    unset, on this generation's marker among the thread's comments.

    `decomposed_at` is written all the same, because it is what the stage's
    own readers date a decomposition by; it is simply not this step's receipt.
    """
    if context.generation.links_announced:
        return
    if _comments.said_under(context.gh, context.issue, _forward_marker(context.generation)) is None:
        _comments._post_issue_comment(
            context.gh,
            context.issue,
            context.state,
            _FORWARD_LINKS.format(
                sha=context.generation.candidate_sha,
                count=len(plan.created),
                children=_child_lines(plan),
                ref=snapshot_ref,
                marker=_forward_marker(context.generation),
            ),
        )
    context.state.set(_DECOMPOSED_AT, _usage._now_iso())
    context.generation = replace(
        context.generation,
        phase=_late_phases.LatePhase.SUPERSEDING,
        links_announced=True,
    )
    _late_park_state._persist(context)


def _forward_marker(generation: LateGeneration) -> str:
    """The receipt this generation's forward-link comment carries."""
    return _FORWARD_LINK_MARKER.format(
        cycle=generation.cycle_id, generation=generation.generation,
    )


def _supersession_marker(context: _LateContext) -> str:
    """The receipt this generation's supersession notice carries."""
    return _SUPERSESSION_MARKER.format(
        issue=context.issue.number,
        cycle=context.generation.cycle_id,
        generation=context.generation.generation,
    )


def _supersession_notice(
    context: _LateContext, plan: _SplitPlan, snapshot_ref: str,
) -> str:
    """What either road tells the pull request it is closing.

    One sentence for both, because what it says is a fact about the SPLIT
    rather than about which pull request carried the work: the umbrella it
    became, the children it went to, the ref it is preserved on, and the exact
    commit. Which pull request hears it is the caller's question.
    """
    return _SUPERSESSION_NOTICE.format(
        parent=context.issue.number,
        count=len(plan.created),
        ref=snapshot_ref,
        sha=context.generation.candidate_sha,
        children=_child_lines(plan),
        marker=_supersession_marker(context),
    )


def _child_lines(plan: _SplitPlan) -> str:
    """The forward links one split owes every reader of it."""
    return "\n".join(
        f"- #{number}: {child['title']}" for number, child in plan.created
    )
