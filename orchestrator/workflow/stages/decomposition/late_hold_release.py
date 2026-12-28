# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Restore held pull-request descriptions and settle displaced hold targets.

Only an exact cycle-owned hold is restored. A failed restoration of an
open pull request refuses the handoff to a different publication target, and
so does an open one still held by a notice this cycle never wrote, which
nothing here may take off and whose preserved description stays recorded.

The hold and its restoration are in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a
late adjudication is asked, and what it may answer" and "Authorizing one
oversized candidate to publish"), and its record in
`docs/state-machine.md#pinned-state` ("Held PR").
"""
from __future__ import annotations

import logging
from dataclasses import replace

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.decomposition import (
    late_hold_reading as _late_hold_reading,
    late_hold_text as _late_hold_text,
)
from orchestrator.workflow.stages.decomposition.late_models import (
    _HeldPr,
    _HeldPrHold,
)

log = logging.getLogger("orchestrator.workflow")


_OPEN_PR_STATE = "open"


def _stale_hold(generation: LateGeneration) -> bool:
    """Whether the recorded hold marks a pull request this record has left.

    One record says it: a publication entry naming a pull request the hold
    does not. `pr_number` moving is deliberately NOT this answer.
    """
    if generation.plan_pr_number is None or generation.plan_pr_body is None:
        return False
    if not generation.publication.is_complete:
        return False
    return generation.publication.published_pr_number != generation.plan_pr_number


def _settled_stale_hold(
    gh: GitHubClient, issue: Issue, generation: LateGeneration,
) -> LateGeneration | None:
    """Release a hold this record has moved off, or refuse to move it.

    Returns the record unchanged where its hold is not stale, the record with
    the hold's slot cleared where the release landed, and None where it did
    not -- which parks the caller, since the alternative is a second hold
    taken over the only copy of the first one's description.

    The slot is cleared in memory and not written here. Where a new hold is
    taken, its capture persists the cleared slot in the one write carrying all
    three new fields; where none is, the cleared record goes back to the
    caller as it stands. A crash before the capture's write leaves the old
    identity standing over a description already put
    back, which the next tick releases again for nothing: the body is no
    longer this cycle's hold, so the release reports nothing and the migration
    runs on.
    """
    if not _stale_hold(generation):
        return generation
    log.info(
        "issue=#%d holds PR #%d while its publication entry names PR #%d; "
        "restoring the first before marking the second",
        issue.number,
        generation.plan_pr_number,
        generation.publication.published_pr_number,
    )
    release = _release_hold(gh, issue, generation)
    if release.failed:
        return None
    return replace(
        release.generation,
        plan_pr_number=None,
        plan_pr_head="",
        plan_pr_body=None,
    )


def _release_hold(
    gh: GitHubClient, issue: Issue, generation: LateGeneration,
) -> _HeldPrHold:
    """Take this generation's hold off the PR it marked, if it still is.

    Which pull request is asked is the generation's own record, not whichever
    one the issue currently points at.

    Neither provenance nor the recorded head is re-asked: the whole body is
    what proves the current text is this generation's to overwrite.

    Only a REUSABLE pull request can hold the caller up; a merged or closed
    one's refused edit is logged and stepped over. A
    pull request that could not be read at all fails closed with the open
    ones: what could not be read might be open.

    Everything else leaves the generation exactly as it arrived with nothing
    touched -- nothing recorded, a body somebody rewrote while the hold stood,
    and one already released.

    Save one: an open pull request still held by a notice this cycle never
    wrote (`late_hold_text._wears_unwritten_hold`), which is left untouched
    and fails as a refused restoration of an open pull request does.
    """
    pr_number = generation.plan_pr_number
    if pr_number is None or generation.plan_pr_body is None:
        return _HeldPrHold(generation=generation)
    held_pr = _late_hold_reading._readable_held_pr(gh, issue, pr_number)
    if held_pr is None:
        return _late_hold_reading._refused(generation)
    if not _late_hold_text._wears_our_hold(generation, held_pr.body):
        return _left_alone(issue, generation, held_pr)
    return _restored_body(gh, issue, generation, held_pr)


def _left_alone(
    issue: Issue, generation: LateGeneration, held_pr: _HeldPr,
) -> _HeldPrHold:
    """Answer for a body this cycle may not restore over, untouched either way."""
    if held_pr.pr_state == _OPEN_PR_STATE and _late_hold_text._wears_unwritten_hold(
        generation, held_pr.body,
    ):
        log.error(
            "issue=#%d PR #%d is held by a notice this cycle never wrote; "
            "leaving it and the preserved description where they are",
            issue.number, held_pr.number,
        )
        return _late_hold_reading._refused(generation)
    log.info(
        "issue=#%d PR #%d does not carry this cycle's hold "
        "verbatim; leaving its description alone",
        issue.number, held_pr.number,
    )
    return _HeldPrHold(generation=generation)


def _restored_body(
    gh: GitHubClient,
    issue: Issue,
    generation: LateGeneration,
    held_pr: _HeldPr,
) -> _HeldPrHold:
    """Write the preserved description back, and say whether it had to land.

    The reusability of the pull request is what decides that, and it is read
    off the same snapshot the edit is made against. A refused edit on an open
    one is a hold still standing on a change somebody can merge, so the caller
    parks; a refused edit on one already merged or closed is untidy and
    nothing more, so the accepted candidate goes on publishing.
    """
    reusable = held_pr.pr_state == _OPEN_PR_STATE
    try:
        gh.edit_pr_body(held_pr.pull_request, generation.plan_pr_body)
    except Exception:
        log.exception(
            "issue=#%d could not restore the description of PR #%d "
            "(state=%s)",
            issue.number, held_pr.number, held_pr.pr_state,
        )
        return _HeldPrHold(generation=generation, failed=reusable)
    return _HeldPrHold(generation=generation)
