# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether the approval a recorded squash was begun under still stands behind publishing it.

`allowance` answers it for the recovery of the squash, and `holds_the_dispatch`
for the dispatcher ahead of the publication reconciliation, which would make
the same push. What the approval has to show, why a landing this issue's own
receipt proves needs none, and what a refusal leaves are in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming, paths as _worktree_paths
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow import transitions as _transitions
from orchestrator.workflow.engine import review_subjects as _review_subjects
from orchestrator.workflow.late_split import collapses as _collapses
from orchestrator.workflow.stages.implementing import (
    late_records as _late_records,
    late_squash_proof as _late_squash_proof,
    late_terminal as _late_terminal,
)
from orchestrator.workflow.stages.validating import (
    approved_evidence as _approved_evidence,
    handoff as _handoff,
    review_coverage as _review_coverage,
    review_parks as _review_parks,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

# What the park asks of a human, worded as the notices of the squash's own
# refusals are.
_UNAPPROVED_RESUMPTION = (
    "squash-on-approval was not resumed: this issue records a squash an "
    "earlier tick began, and the approval it was begun under does not stand "
    "behind publishing it -- its review subject or evidence claim is missing, "
    "`null`, or unreadable, the subject names another commit than the head "
    "the record names, the evidence it was proved over no longer stands, or "
    "the record of the squash itself will not read -- so nothing was pushed "
    "and the PR was not relabeled. Nothing was discarded: the commits that "
    "squash was begun over are reachable from the head the record names. "
    "Reconcile the branch and the record by hand (or restore what the approval "
    "rests on) and the next tick answers from what it finds."
)


def holds_the_dispatch(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, label: str | None, state: PinnedState,
) -> bool:
    """Whether the dispatcher stops this tick for a collapse not shown to be backed.

    Asked ahead of the publication reconciliation, on every label it publishes onto a pull request
    from (`transitions.publishes_onto_a_pull_request`), since a relabel moves
    the issue and not the debt the squash left, and answered as the recovery
    answers it (`allowance`), measured from the comment as the dispatcher read
    it; a landing the receipt proves lets the tick on. A claimed squash over a
    record or a checkout no live work may use holds the tick with nothing
    parked (`_admitted`) -- save over work that has ended, which goes on to the
    stage terminal.
    """
    if not _transitions.publishes_onto_a_pull_request(label):
        return False
    if _collapses.carries_pending_collapse(state) and not _admitted(spec, issue, state):
        return not _late_terminal._work_has_ended(gh, issue, state)
    held = _handoff._Held(None, comment=dict(state.state_data))
    return allowance(gh, spec, issue, state, held) is None


def allowance(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState, held: _handoff._Held,
) -> str | None:
    """What a claimed squash may publish this tick: None where nothing, the tick held or parked.

    "" where nothing binds it: no collapse claimed, an approval standing
    behind the one claimed, or work that has ended, which is the stage
    terminal's. A commit where no approval is shown to stand and this issue's
    receipt proves its push already landed: the one commit the recovery may
    publish, as a no-op leased on itself (`_Gate.no_op_of`). `held` is what a
    park's write is measured from (`handoff._Held`).
    """
    if not _collapses.carries_pending_collapse(state):
        return ""
    collapse = _collapses.read_pending_collapse(state)
    stands = collapse is not None and _approval_stands(gh, issue, state, collapse.head)
    if stands or _late_terminal._work_has_ended(gh, issue, state):
        return ""
    landed = _receipted_landing(gh, spec, issue, state, collapse)
    if landed:
        return landed
    if stands is None:
        log.info(
            "issue=#%d could not read what the approval behind its recorded squash "
            "rests on; holding its publication for a later tick", issue.number,
        )
        return None
    parked = state.get(_pinned_keys.PARK_REASON) == _state._REASON_SQUASH_FAILED
    if not (parked and state.get(_pinned_keys.AWAITING_HUMAN)):
        log.warning(
            "issue=#%d records a squash no approval stands behind publishing; "
            "parking rather than publishing it", issue.number,
        )
        _review_parks.parks_the_failed_squash(gh, issue, state, _UNAPPROVED_RESUMPTION, held)
    return None


def _admitted(spec: _config_models.RepoSpec, issue: Issue, state: PinnedState) -> bool:
    """Whether a claimed squash may be answered at all: its record's branch and the tree at its path the issue's own.

    The squash is published on that branch from that tree, and the park the
    answer can take speaks for both, so a record naming no branch live work
    may use, or a tree there on any other branch, is answered by nothing.
    """
    if _naming._admitted_branch(state, spec, issue.number) is None:
        log.warning(
            "issue=#%d records no branch live work may use; parking and publishing "
            "nothing for the squash it records", issue.number,
        )
        return False
    try:
        _worktree_creation._retained_checkout(spec, issue.number)
    except _naming.BranchRefused:
        return False
    return True


def _receipted_landing(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    collapse: _collapses.LateCollapse | None,
) -> str:
    """The commit this issue's receipt proves `collapse`'s push already landed, over the checkout at its path; or ""."""
    if collapse is None:
        return ""
    worktree = _worktree_paths._worktree_path(spec, issue.number)
    landed = _late_squash_proof._receipted_landing(_late_records._gate(gh, spec, issue, state, worktree), collapse)
    if landed:
        log.info(
            "issue=#%d records a squash no approval stands behind whose push its own receipt proves "
            "landed as %s; finishing only that commit as the leased no-op it is, with the move past it "
            "left to a fresh review", issue.number, landed,
        )
    return landed


def _approval_stands(gh: GitHubClient, issue: Issue, state: PinnedState, planned: str) -> bool | None:
    """Whether the recorded approval, of `planned`, still stands on its evidence, report, and requirements.

    The first not shown to stand decides: False where it does not, None where it could not be read.
    """
    subject = state.get(_review_subjects.APPROVED_SUBJECT)
    if _review_subjects.ReviewSubject.identity_recorded_in(subject) is None:
        return False
    if _review_subjects.ReviewSubject.commit_recorded_in(subject) != planned:
        return False
    stands = _approved_evidence.stands(gh, state)
    if stands:
        stands = _review_coverage._approval_stands(gh, state)
    if stands:
        stands = _review_coverage._requirements_stand(gh, issue, state)
    return stands
