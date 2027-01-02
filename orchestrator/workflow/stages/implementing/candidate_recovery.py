# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Commit-pinned implementation recovery and admission through the size gate.

An approved or frozen candidate names the exact work recovery must prove.
A missing, moved, or unreadable candidate remains held. Every publication
checks the tree and passes the size gate before handing approved work on, a
completed run's report recorded between the two.

See `docs/workflow.md#the-size-gate-and-the-late-adjudication` ("The size gate a committed candidate passes").
"""
from __future__ import annotations

from pathlib import Path

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import (
    creation as _worktree_creation,
    naming as _naming,
    paths as _worktree_paths,
)
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import (
    captured_report as _captured_report,
    checkout_parks as _checkout_parks,
    state as _dev_state,
)
from orchestrator.workflow.engine import guards as _guards
from orchestrator.workflow.stages.implementing import (
    late_approval_reading as _late_approval_reading,
    late_evidence as _late_evidence,
    late_gate as _late_gate,
    late_park_state as _late_park_state,
    publication as _publication,
    state as _state,
    unreported_recovery as _unreported_recovery,
)
from orchestrator.workflow.stages.implementing.models import _AgentWork, _ApprovedWork, _RecoveredWork


def _publish_committed_work(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    work: _AgentWork,
) -> None:
    """Publish a worktree that carries a new commit, or stop at the first step that holds it.

    Stages the read-only baseline's retirement whichever way the tree reads. A tree not provably clean parks
    where `captured_report.parks_beside_the_capture` lets it, and only holds the tick otherwise. A recording that
    ends the tick and each hold `unreported_recovery` takes stop it ahead of the size gate, with nothing measured,
    pushed, or opened. What goes on to the push is the commit the gate let through, where it proved one.
    """
    state.set(_state._READ_ONLY_BASELINE_SHA, None)
    tree = _worktree_status._worktree_status(work.worktree)
    if not tree.is_clean:
        # A status that did not read is no proof of a loose tree: a capture the
        # run left pending is kept and the tick held for a reading that returns.
        unread = not (tree.readable or tree.paths)
        if _captured_report.parks_beside_the_capture(gh, issue, state, work.agent_result, unread=unread):
            _checkout_parks._on_unpublishable_tree(
                gh, issue, state,
                _guards._ParkedRun(
                    work.agent_result,
                    _guards._ROUTE_CANDIDATE_PUBLICATION,
                ),
                tree,
            )
        return
    _unreported_recovery._waives_an_incomplete_run(gh, issue, state, work)
    if _captured_report.recording_stops_the_tick(gh, issue, state, work.agent_result):
        return
    if _unreported_recovery._holds_an_unfinished_run(gh, issue, state, work):
        return
    if isinstance(work, _RecoveredWork) and (
        _unreported_recovery._holds_unreported_work(
            gh, spec, issue, state, work.candidate_sha,
        )
    ):
        return
    verdict = _late_gate._holds_committed_work(
        gh, spec, issue, state, work,
    )
    if verdict.held:
        return
    _publication._on_commits(
        gh, spec, issue, state,
        _ApprovedWork(
            work.agent_result, work.worktree, verdict.candidate_sha,
            verdict.delivered_pr,
        ),
    )


def _carries_a_late_commit(
    spec: _config_models.RepoSpec, state: PinnedState, worktree: Path,
) -> bool:
    """Whether this checkout's head is off the watermark a timeout park kept, with commits ahead of base.

    A refusal is a silent False, the issue being parked already: a tree not found or
    not provably clean, a watermark missing or empty, a head unread or still on
    it, and one that moved with no commit counted ahead of base.
    """
    if not worktree.exists():
        return False
    if not _worktree_status._worktree_status(worktree).is_clean:
        return False
    pre_sha = state.get(_dev_state._PRE_IMPLEMENT_SHA)
    if not isinstance(pre_sha, str) or not pre_sha:
        return False
    now_sha = _verification_probes._head_sha(worktree)
    if not now_sha or now_sha == pre_sha:
        return False
    return _worktree_creation._has_new_commits(spec, worktree)


def _holds_approved_commit(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    worktree: Path,
) -> bool:
    """Take up the publication an approval licensed, or park for its checkout.

    False where the record names no approved commit. Otherwise this owns the
    tick rather than proving the checkout and handing it back to the
    ahead-of-base shortcut. A branch whose base has since absorbed the commit
    -- or a probe that simply could not answer -- reads there as an issue with
    nothing to publish and buys a second developer run.
    """
    if not _late_approval_reading._approved_commit(state):
        return False
    if _late_evidence._holds_unpublished_commit(gh, issue, state, worktree):
        return True
    _dispose_approved_commit(gh, spec, issue, state, worktree)
    return True


def _dispose_approved_commit(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    worktree: Path,
) -> None:
    """Hand the approved commit to `_publish_committed_work`, named on the work (`_RecoveredWork`)."""
    _publish_committed_work(
        gh, spec, issue, state, _RecoveredWork(
            _unreported_recovery._recovery_result(
                state, "(orchestrator recovery: publishing the approved commit)",
            ),
            worktree,
            _late_approval_reading._approved_commit(state),
        ),
    )


def _holds_unreconciled_candidate(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState
) -> bool:
    """Dispose a recorded candidate no park stands beside, or hold for what it lacks; whether there was one.

    The record names the candidate, so it is disposed against that rather than
    through the ahead-of-base shortcut, for the reason `_holds_approved_commit`
    gives.

    Returns False for every issue that has no frozen candidate to reconcile,
    and for one already parked -- there the park owns the tick.

    The branch and the checkout are admitted before either commit is proved, as
    the publication behind it would prove them: the size gate ahead of that
    publication records what it measures as this issue's candidate and can
    hand it to an adjudication, so a record naming no branch live work may
    use, or a tree at the issue's path that is not proven the issue's own,
    raises `naming.BranchRefused` with nothing measured or written.
    """
    if state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    if not _late_park_state._recorded_candidate(state):
        return False
    _naming._resolve_branch_name(state, spec, issue.number)
    wt = _worktree_creation._retained_checkout(spec, issue.number, rebasing=True)
    if wt is None:
        wt = _worktree_paths._worktree_path(spec, issue.number)
        _late_evidence._holds_missing_candidate(gh, spec, issue, state, wt)
    elif not _reconcilable(gh, spec, issue, state, wt):
        _dispose_recorded_candidate(gh, spec, issue, state, wt)
    gh.write_pinned_state(issue, state)
    return True


def _reconcilable(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    worktree: Path,
) -> bool:
    """Whether anything about the recorded pair stops this reconciliation."""
    if _late_evidence._holds_absent_candidate(gh, spec, issue, state, worktree):
        return True
    if _late_evidence._holds_moved_candidate(gh, spec, issue, state, worktree):
        return True
    return _late_evidence._holds_absent_base(gh, spec, issue, state, worktree)


def _dispose_recorded_candidate(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    worktree: Path,
) -> None:
    """Finish the disposition an earlier tick left open, the candidate named on the work (`_RecoveredWork`)."""
    _publish_committed_work(
        gh, spec, issue, state, _RecoveredWork(
            _unreported_recovery._recovery_result(
                state, "(orchestrator recovery: reconciling the frozen candidate)",
            ),
            worktree,
            _late_park_state._recorded_candidate(state),
        ),
    )
