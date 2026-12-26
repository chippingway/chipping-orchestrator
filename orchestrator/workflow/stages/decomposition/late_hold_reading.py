# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Choose and read the pull request a late candidate may hold.

A recorded hold outranks publication context, which outranks the issue
pointer. Only that last path requires discussion-plan provenance, and an
unreadable pull request supplies no permission to edit its description.

The hold protocol is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a
late adjudication is asked, and what it may answer"), and its record in
`docs/state-machine.md#pinned-state` ("Held PR").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.decomposition.late_models import (
    _HeldPr,
    _HeldPrHold,
)
from orchestrator.workflow.stages.implementing import handler as _implementing

log = logging.getLogger("orchestrator.workflow")


# Whichever pull request this issue currently records. Shared with every other
# stage that reads it, and it names a plan only sometimes -- which is why the
# provenance beside it decides whether the hold may touch the description.
_PR_NUMBER = "pr_number"


def _refused(generation: LateGeneration) -> _HeldPrHold:
    """The answer every refusal here gives: nothing marked, caller parks."""
    return _HeldPrHold(generation=generation, failed=True)


def _hold_subject(
    state: PinnedState, generation: LateGeneration,
) -> int | None:
    """Which pull request this generation's hold is taken on, if any.

    Three sources, in order: a hold already recorded, the pull request a
    publication entry names, and the issue's own record. A hold the record
    has MOVED OFF has already been released by the time this is asked.
    """
    if generation.plan_pr_number is not None and (
        generation.plan_pr_body is not None
    ):
        return generation.plan_pr_number
    if generation.publication.is_complete:
        return generation.publication.published_pr_number
    return _pinned_values.as_identity(state.get(_PR_NUMBER))


def _may_be_held(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    generation: LateGeneration,
    held_pr: _HeldPr,
) -> bool:
    """Whether THIS snapshot is a pull request this generation may mark.

    One answer for each way a target is named, and each is settled by the
    record that named it rather than derived a second time. A hold already
    taken is one this generation is entitled to keep: whether the description
    could be replaced was decided on the snapshot that WAS replaced, and
    re-asking would strand a "do not merge" notice on a pull request no retry
    would ever re-apply to and no release could put a body back on. A pull
    request the publication entry names is the one the candidate was measured
    against, which the gate proved open and froze. Anything else is whatever
    the issue currently records, and that has to be shown to be its plan.
    """
    if generation.plan_pr_number == held_pr.number and (
        generation.plan_pr_body is not None
    ):
        return True
    if generation.publication.published_pr_number == held_pr.number and (
        generation.publication.is_complete
    ):
        return True
    return _plan_provenance(gh, issue, state, held_pr)


def _plan_provenance(
    gh: GitHubClient, issue: Issue, state: PinnedState, held_pr: _HeldPr,
) -> bool:
    """Whether THIS snapshot of the recorded pull request is the plan.

    The question only a target taken off `pr_number` has to answer. Read
    through the implementing stage's own answer, about this snapshot's head.
    """
    is_plan = _implementing._recorded_pr_is_the_plan(state, held_pr.head_sha)
    if not is_plan:
        log.info(
            "issue=#%d PR #%d is not this issue's plan; leaving its "
            "description alone",
            issue.number, held_pr.number,
        )
    return bool(is_plan)


def _readable_held_pr(
    gh: GitHubClient, issue: Issue, pr_number: int,
) -> _HeldPr | None:
    """Read the pull request to hold, or None if GitHub could not be asked.

    The fetch and every field the hold decides on are read together, inside
    one guard, because a PyGithub pull request is lazy: `get_pr` asks GitHub
    nothing and the request that can fail is the first attribute read.
    """
    try:
        return _read_held_pr(gh, pr_number)
    except Exception:
        log.exception(
            "issue=#%d could not read PR #%d for the late hold",
            issue.number, pr_number,
        )
        return None


def _read_held_pr(gh: GitHubClient, pr_number: int) -> _HeldPr:
    """Fetch one pull request and read every field a decision is made on.

    Every read is here so every read is inside the caller's guard. The head
    defaults to empty rather than raising on a shape without one, and text
    that is not a whole object id reads as empty too: a head nobody can name
    is not the plan commit either way, and it is not one this domain would
    record, since the pinned write and both sinks take a commit or nothing.
    What must not happen is the read itself escaping, so the shape is answered
    here and the refusal is made where the head is needed.
    """
    held_pr = gh.get_pr(pr_number)
    return _HeldPr(
        pull_request=held_pr,
        number=held_pr.number,
        body=held_pr.body or "",
        head_sha=_formats.as_hex(
            getattr(held_pr.head, "sha", ""), _formats.COMMIT_LENGTHS,
        ) or "",
        pr_state=gh.pr_state(held_pr),
    )
