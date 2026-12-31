# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The squash this issue began, answered before anything else runs an agent.

Three things the pinned comment may still carry are answered here: a collapse record no tick has finished, the
label move a settled handoff is owed, and carried evidence that does not answer for its head. Why they come
ahead of every route that could point an agent at the branch, which parks hold the tick, and what the label
moves over, are in `docs/state-machine.md#_handle_validating-label-workflowvalidating`.

The checkout is read where it is there and built only where it is not
(`_checkout_of`).
"""
from __future__ import annotations

import logging
from pathlib import Path

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import (
    creation as _worktree_creation,
    naming as _naming,
)
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import verification_durable as _durable, verification_proof as _proof
from orchestrator.workflow.late_split import (
    collapses as _collapses,
    handoffs as _late_handoffs,
)
from orchestrator.workflow.stages.implementing import (
    late_records as _late_records,
)
from orchestrator.workflow.stages.validating import (
    approval as _approval,
    handoff as _handoff,
    models as _models,
    review_coverage as _review_coverage,
    squash_approval as _squash_approval,
    squash_evidence as _squash_evidence,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")


def _recovers_a_recorded_collapse(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
) -> bool:
    """Finish a squash this issue began, or say there is none to finish.

    True is a tick this route owned, whatever became of it, and nothing below
    may run. False, on an issue with nothing recorded, is read off the pinned comment
    alone: the collapse record, asked for presence rather than readability
    (`collapses.carries_pending_collapse`), the settled handoff, and the current evidence.
    """
    held = _handoff._Held(None, comment=dict(state.state_data))
    if _collapses.carries_pending_collapse(state):
        return _finished_collapse(gh, spec, issue, state, held)
    return _finished_handoff(gh, spec, issue, state, held) or _retires_an_unanswered_carry(gh, issue, state)


def _retires_an_unanswered_carry(gh: GitHubClient, issue: Issue, state: PinnedState) -> bool:
    """Invalidate carried evidence that does not answer for its head; True where the tick went on it.

    What it retires (`squash_evidence._invalidates`) is staged on the comment read
    afresh and committed guarded by that reading (`verification_durable`), owning
    only `squash_evidence.INVALIDATES`, in a
    commit of its own, the tick spent on it so the round below starts from the
    comment as written. A bound record or the approval's claim that moved, before that
    reading or under the commit, a comment that will not read, and a commit
    nobody confirmed hold the tick for the next to ask again. Where the comment
    has no room to retire the record (`squash_evidence._invalidates` says what
    goes all the same), the tick carries on, and a comment already carrying
    that refusal is sent nothing.
    """
    if not _squash_evidence.carry_unanswered(state):
        return False
    durable, refused = _durable.durable_comment(gh, issue, state, _squash_evidence.CARRY_ANSWERS_ON)
    if refused is None:
        guard = _durable.guarded(durable, _squash_evidence.INVALIDATES, _squash_evidence.CARRY_ANSWERS_ON)
        retired = _squash_evidence._invalidates(durable)
        log.log(
            logging.INFO if retired else logging.ERROR,
            "issue=#%s its carried verification evidence no longer answers for the review it was carried "
            "for; %s, and retiring the approval it was carried for where that still stands",
            issue.number, "invalidating it" if retired else "no room to invalidate it",
        )
        refused = _durable.lands(gh, issue, state, guard, durable)
        if refused is None:
            return retired
    log.info(
        "issue=#%s is not invalidating the carried verification evidence that no longer "
        "answers: %s", issue.number, refused.refusal,
    )
    return True


def _finished_collapse(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    held: _handoff._Held,
) -> bool:
    """Take the recovery, or hold the tick for a park it did not word or a push no approval stands behind.

    The branch the squash publishes, and the tree standing at the issue's
    path, are held to the issue's own before any of it, reading only: a
    refusal (`naming.BranchRefused`) comes before a park is taken or the
    collapse is touched.
    """
    _naming._resolve_branch_name(state, spec, issue.number)
    _worktree_creation._retained_checkout(spec, issue.number)
    if _held_by_another_park(gh, spec, issue, state):
        return True
    no_op_of = _squash_approval.allowance(gh, spec, issue, state, held)
    if no_op_of is None:
        return True
    # No reviewer ran on this road, so a squash made afresh references the pull
    # request the pinned comment records.
    _approval._squashed_and_handed_off(
        _late_records._gate(
            gh, spec, issue, state, _checkout_of(spec, issue, state),
        ).bound_to(no_op_of),
        _naming._resolve_branch_name(state, spec, issue.number),
        state.get(_pinned_keys.PR_NUMBER),
        held,
    )
    return True


def _checkout_of(
    spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
) -> Path:
    """The checkout this recovery reads, never one it rebuilt over.

    A worktree already on disk is taken exactly as it stands, once it is proven the
    issue's own (`creation._retained_checkout`). The sharpest shape a collapse is
    interrupted in is the branch rewound and not yet recommitted: HEAD is the
    base, so the checkout carries nothing over it, and every change the squash
    was about is in the INDEX. `_ensure_worktree` can try to force-remove such a
    checkout (`creation._reused_checkout`), and a removal that went through
    would take the staged collapse, the tree a human was asked to reconcile,
    and any repair they had staged, and leave the record standing over a
    branch sitting on its base.

    One is built only where there is none. A host that lost the worktree has
    nothing in it to preserve, and the recovery then answers from whichever history
    the clone's own branch holds, or from a new branch at `<remote>/<base>` where
    the clone has none.
    """
    standing = _worktree_creation._retained_checkout(spec, issue.number)
    if standing is not None:
        return standing
    return _worktree_creation._ensure_worktree(
        spec, issue.number,
        branch=_naming._resolve_branch_name(
            state, spec, issue.number,
        ),
    )


def _held_by_another_park(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
) -> bool:
    """Whether a park this recovery did not word is still holding the tick.

    Its OWN park (`squash_failed`) holds nothing: the recovery is taken again
    over it on every tick. Any other holds until a human replies, and the reply
    then clears the park and is marked consumed, both staged.
    """
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    if state.get(_pinned_keys.PARK_REASON) == _state._REASON_SQUASH_FAILED:
        return False
    awaiting = _models._AwaitingValidation.build(gh, spec, issue, state)
    if not awaiting.comments:
        return True
    awaiting.clear_park()
    awaiting.consume_comments()
    return False


def _finished_handoff(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    held: _handoff._Held,
) -> bool:
    """Move the label a finished squash's handoff never got to move; True where the tick went on it.

    Reached only where nothing claims an outstanding rewrite. A record that is
    not a whole commit id is dropped, and the tick carries on to the round it
    would have skipped.

    The evidence is asked before the approval's coverage (`_handoff_stands`). A carry it is still
    owed, or a refusal, which ends the record, is written in a guarded commit of its
    own (`handoff.CARRIED`), and nothing moves on that tick; a reading nobody could
    take, or a carry not yet settled, holds the tick with nothing written.

    A record the coverage refuses is dropped, and a settled carry onto its commit
    invalidated with it (`squash_evidence.SquashEvidence.drops_the_handoff`).
    That drop rides whatever write the rest of the tick makes, since a tick that
    writes nothing comes back to the same reading and answers it the same way.
    """
    settled = _late_handoffs.read_settled_handoff(state)
    if not settled:
        _late_handoffs.clear_settled_handoff(state)
        return False
    # The move hands the branch and the tree at the issue's path to the docs
    # pass, so both are held to the issue's own before the record is read
    # against anything, settled, dropped, or spent on the relabel.
    _naming._resolve_branch_name(state, spec, issue.number)
    _worktree_creation._retained_checkout(spec, issue.number)
    carried = _squash_evidence.carried_onto(_proof.ProofReading(gh, spec, issue, state), settled)
    if not carried.answers:
        if not carried.holds and _handoff._holds_its_records(
            gh, issue, state, "record what the evidence its approval rests on owes the squash", held,
        ):
            held.settles(gh, issue, state, carried, _handoff.CARRIED)
        return True
    standing = _handoff_stands(gh, issue, state, settled)
    if standing:
        _approval._hands_to_documenting(gh, issue, state, held)
    elif standing is False:
        carried.drops_the_handoff(state)
    return standing is not False


def _handoff_stands(
    gh: GitHubClient, issue: Issue, state: PinnedState, settled: str,
) -> bool | None:
    """Whether what the settled handoff was owed over still stands (`review_coverage._approval_holds`); None unread."""
    covered = _review_coverage._approval_holds(gh, issue, state, settled)
    if covered is False:
        log.info(
            "issue=#%s carries verification evidence, a developer report, "
            "requirements, or a head its approval did not cover; dropping the "
            "settled squash handoff for the round below", issue.number,
        )
    return covered
