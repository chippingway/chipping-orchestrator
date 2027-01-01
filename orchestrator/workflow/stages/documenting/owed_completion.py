# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A docs pass already finished whose completion a later tick still owes, finished with no second agent run.

A receipt the size gate left (`docs_settled_sha`) is told apart from an
unpublished candidate two ways: by the code-publication receipt
(`_finishes_an_owed_completion`), and otherwise by the checkout
(`_finished_settled_docs`). A completion whose write landed and whose relabel
did not leaves no receipt, and is told by the completion record itself and the
stamp beside it (`_established`).

When each is asked, and what leaves and retires each record, is in
`docs/state-machine.md#_handle_documenting-label-workflowdocumenting` ("`_handle_documenting`").
"""
from __future__ import annotations

import logging

from orchestrator.git.measurement import commits as _measurement_commits
from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_formats as _formats, pinned_keys as _pinned_keys
from orchestrator.workflow.engine import final_docs_records as _final_docs
from orchestrator.workflow.stages.documenting import (
    final_completion as _final_completion,
    handoff as _handoff,
    models as _models,
    state as _state,
)
from orchestrator.workflow.stages.implementing import late_publication_state as _late_publication_state
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

_HEAD = "HEAD"

_SETTLED_DOCS_NOTICE = (
    ":books: documenting pass: docs commit `{commit}` is already on this pull "
    "request; this tick finished the handoff it was still owed. No second "
    "pass was run."
)


def _finishes_an_owed_completion(ctx: _models._DocumentingContext) -> bool:
    """Finish a completion the records prove owed, ahead of every question about its approval; True where handled.

    A published pass whose receipts prove its publication, with no park
    standing and this host's checkout on it, is handed to its completion
    whether or not that write lands. A completion whose write already landed
    is relabelled to `in_review` and nothing else (`_established`). Anything
    else is left to the ordinary road.
    """
    settled = _formats.as_hex(ctx.state.get(_state._SETTLED_DOCS_SHA), _formats.COMMIT_LENGTHS)
    unparked = not ctx.state.get(_pinned_keys.AWAITING_HUMAN)
    if settled and unparked and _publication_proved(ctx.state, settled):
        wt = _worktree_creation._ensure_pr_worktree(ctx.spec, ctx.issue.number, branch=ctx.branch)
        if not _standing_on(wt, settled):
            return False
        _final_completion._completes_published(ctx, settled, _SETTLED_DOCS_NOTICE.format(commit=settled))
        return True
    if not _established(ctx.state):
        return False
    log.info(
        "issue=#%d its final docs pass's completion landed with its relabel lost; finishing the relabel to `%s`",
        ctx.issue.number, WorkflowLabel.IN_REVIEW,
    )
    ctx.gh.set_workflow_label(ctx.issue, WorkflowLabel.IN_REVIEW)
    return True


def _finished_settled_docs(ctx: _models._DocumentingContext, wt, ahead: int) -> bool:
    """Finish a docs pass whose commit the pull request already carries, completing it into `in_review`.

    Only where the checkout stands on the commit the receipt names and `ahead`,
    counted over a fresh fetch that found the checkout not behind, is 0: the
    two together say the remote stood there too. Anything else leaves the
    receipt where it is.

    True once the completion is handed the receipt, whether or not its write
    landed. A park over a docs commit its own run did not pass on is left to
    the pass the continue resumes (`final_completion._reruns_the_pass`).
    """
    settled = _formats.as_hex(ctx.state.get(_state._SETTLED_DOCS_SHA), _formats.COMMIT_LENGTHS)
    if not settled or ahead > 0 or _final_completion._reruns_the_pass(ctx.state):
        return False
    if not _standing_on(wt, settled):
        return False
    _final_completion._completes_published(ctx, settled, _SETTLED_DOCS_NOTICE.format(commit=settled))
    return True


def _established(state: PinnedState) -> bool:
    """Whether a pass's completion landed whole with no receipt left: its record, its stamp, and its approval agree.

    The record reads whole and still follows the approval `state` records, on
    the pull request it pins (`FinalDocs.follows`); the stamp names the head
    it completed on, with the verdict that head earns, and no receipt or park
    stands beside them. Read off the pinned comment alone.
    """
    final = _final_docs.read_final_docs(state)
    if final is None or state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    if state.get(_state._SETTLED_DOCS_SHA) is not None:
        return False
    verdict = _handoff._NO_CHANGE if final.final_head == final.entry_head else _final_completion._UPDATED
    stamped = (state.get(_state._CHECKED_DOCS_SHA), state.get(_pinned_keys.DOCS_VERDICT))
    return stamped == (final.final_head, verdict) and final.follows(state)


def _publication_proved(state: PinnedState, settled: str) -> bool:
    """Whether the code-publication receipt names `settled` as published onto the pull request the issue pins.

    Only a whole commit id on the pinned pull request, each read fail-closed.
    """
    number = _late_publication_state._recorded_pull_request(state)
    published = (
        _late_publication_state._published_commit(state),
        _late_publication_state._published_pull_request(state),
    )
    return bool(number) and published == (settled, number)


def _standing_on(wt, settled: str) -> bool:
    """Whether this checkout is the commit a settled receipt names.

    Proved rather than read (`commits._prove_candidate_commit`): a HEAD this
    host cannot peel to a commit matches nothing, whatever id it names.
    """
    proved = _measurement_commits._prove_candidate_commit(wt, _HEAD)
    if proved.is_frozen and proved.sha == settled:
        return True
    log.error(
        "the checkout at %s stands on %s rather than the settled docs commit "
        "%s; leaving the receipt for a tick that can prove it",
        wt, proved.sha or "an unreadable head", settled,
    )
    return False
