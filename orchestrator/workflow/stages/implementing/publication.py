# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Turning a committed worktree into a pushed branch, a PR, and a handoff.

The order here is what makes the step re-runnable: ONE commit is named and
recorded, pushed, a pull request reused or opened over it, a receipt written,
and only then the handoff made.

The proofs around them are in `docs/state-machine.md#_handle_implementing-label-workflowimplementing`.
"""
from __future__ import annotations

import logging
from pathlib import Path

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git import branch_transport as _branch_transport, push_questions as _push_questions
from orchestrator.git.measurement import commits as _measurement_commits
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming, paths as _worktree_paths
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.workflow.engine import (
    guards as _guards,
    report_binding as _report_binding,
)
from orchestrator.workflow.stages.implementing import (
    checkout_guards as _checkout,
    dev_pr as _dev_pr,
    late_approval_reading as _late_approval_reading,
    late_approval_state as _late_approval_state,
    late_publication_state as _late_publication_state,
    models as _models,
    push_barrier as _barrier,
    report_handoff as _report_handoff,
)

log = logging.getLogger("orchestrator.workflow")

_UNPROVABLE_HEAD_PARK = (
    "{mentions} this issue's worktree could not say which commit it is on "
    "({failure}), so nothing was published. A push named against no commit "
    "sends whatever the branch has become by the time git runs it, and leaves "
    "nothing on the issue afterwards saying which commit that was -- so the "
    "two proofs taken around the push have nothing to hold the checkout to "
    "either, and review is handed whatever is there. Nothing was discarded, "
    "the commit is still in the worktree, and the branch is untouched. Clear "
    "what is stopping the read, then reply and the orchestrator will resume "
    "the session."
)


def _leased_against(
    state: _pinned_state.PinnedState,
    approved: _models._ApprovedWork,
    published: str,
) -> str | None:
    """The SHA the remote ref has to be at for this push to be allowed.

    None lets `_pushes` read the remote's own tip, which is right for the
    ordinary initial publication.

    It is wrong for a publication the gate admitted BECAUSE the pull request
    is already standing on the commit. That answer is a reading, and between
    it and this push the branch is somebody else's to move: leased against a
    fresh reading, a tip that moved in the window is adopted as the lease and
    the candidate is force-pushed over it. Leased against the commit the proof
    was about, the same push sends nothing where the branch has not moved and
    is refused outright where it has.

    An approval taken on the PUBLISHED side is pinned to the head it was taken over.
    """
    if approved.delivered_pr:
        return published
    return _late_approval_reading._approved_lease(state) or None


def _pushes(
    spec: _config_models.RepoSpec,
    issue: Issue,
    work: _models._PRWork,
    published: str,
    pinned: str | None,
) -> bool:
    """Push `published` from `work`'s checkout, leased against `pinned` or the remote's own tip read here.

    The lease is in hand before the checkout's last proof, never read behind
    it, and a branch the remote does not have is leased as empty. The same proof
    is handed in as the push's own question (`push_questions`), asked again
    immediately before `git push`. A remote that would not say answers False, as
    a push git refused does.
    """
    lease = pinned
    if lease is None:
        lease = _branch_transport._remote_branch_read(spec, work.worktree, work.branch).sha
    if lease is None:
        return False
    _worktree_creation._proven_checkout(spec, issue.number, work.worktree, rebasing=True)
    with _push_questions.asked_before_the_push(
        _worktree_creation._proven_checkout, spec, issue.number, work.worktree, rebasing=True,
    ):
        return _branch_transport._push_branch(
            spec, work.worktree, work.branch, revision=published, force_with_lease=lease,
        )


def _publication_intent(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    approved: _models._ApprovedWork,
    worktree: Path,
) -> str | None:
    """The one commit this publication is about, named before it is recorded or pushed.

    The gate names it wherever it proved one, and otherwise the checkout does.
    None stops the publication: the checkout is not on the commit the gate
    approved, or cannot say what it is on at all.
    """
    if approved.candidate_sha:
        if _checkout._moved_off_the_candidate(
            gh, issue, state, approved, worktree,
        ):
            return None
        return approved.candidate_sha
    proved = _measurement_commits._prove_candidate_commit(
        worktree, _checkout._HEAD,
    )
    if proved.is_frozen:
        return proved.sha
    log.error(
        "issue=#%s worktree cannot name the commit it is on (%s); refusing to "
        "publish a branch under no commit", issue.number, proved.failure,
    )
    _checkout._park_for_the_checkout(
        gh, issue, state,
        _UNPROVABLE_HEAD_PARK.format(
            mentions=config.HITL_MENTIONS, failure=proved.failure,
        ),
    )
    return None


def _recorded_intent(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    published: str,
) -> str:
    """Make the commit about to be pushed durable, if it is not already.

    Why ahead of the push is in
    `docs/workflow.md#the-size-gate-and-the-late-adjudication`. A record already
    naming it is left alone, which keeps the grounds it was recorded on: the
    write below is for a debt this owner is minting, not for one it is
    re-asserting.
    """
    if _late_approval_reading._approved_commit(state) == published:
        return published
    _owes_the_handoff(state, published)
    gh.write_pinned_state(issue, state)
    return published


def _on_commits(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    approved: _models._ApprovedWork,
) -> None:
    """Push the branch, open or reuse its PR, and hand off to validating.

    Nothing is pushed where `_publication_intent` names no commit, where the tree
    is not provably clean, or where the work ended before the push
    (`push_barrier`), and a push that failed parks with no pull request opened. A
    handoff refused past the receipt is staged as owed.

    A tree at the issue's path on any other branch raises `naming.BranchRefused`:
    on entry and behind the head's read with nothing recorded here, and at the
    push, and before a pull request looked up by branch is reused or one opened,
    with the intent standing for the retry.
    """
    wt = _worktree_creation._proven_checkout(
        spec, issue.number, _worktree_paths._worktree_path(spec, issue.number), rebasing=True,
    )
    published = _publication_intent(gh, issue, state, approved, wt)
    if published is None:
        return
    _worktree_creation._proven_checkout(spec, issue.number, wt, rebasing=True)
    _recorded_intent(gh, issue, state, published)
    if _checkout._dirtied_before_the_push(
        gh, issue, state, published, wt,
    ) or _barrier._ended_before_the_push(gh, spec, issue, state, approved):
        return
    work = _models._PRWork(
        approved.agent_result, wt, _naming._resolve_branch_name(state, spec, issue.number),
        approved.delivered_pr, published,
    )
    if not _pushes(spec, issue, work, published, _leased_against(state, approved, published)):
        # Parked, since the intent recorded above would otherwise bring every
        # poll back into this push (`candidate_recovery._holds_approved_commit`).
        _guards._park_awaiting_human(
            gh, issue, state,
            f"{config.HITL_MENTIONS} git push failed; see orchestrator logs.",
            reason="push_failed",
            bounded=True,
        )
        # The caller writes pinned state after we return.
        return
    pr, opened = _dev_pr._reuse_or_open_pr(gh, spec, issue, state, work)
    if pr is None:
        return
    # The receipt names no head it replaced rather than leaving whatever the last
    # published-side push wrote, and it names the pull request because `pr_number`
    # is the relabel's. Written ahead of every request below: one that dies with
    # the receipt only in memory leaves an opened pull request nothing records.
    _late_publication_state._record_publication(
        state, published, "", getattr(pr, "number", 0) or 0,
    )
    gh.write_pinned_state(issue, state)
    if opened:
        _dev_pr._announce_opened_pr(gh, issue, state, pr, work.branch)
    if not _report_handoff._hands_on(
        gh, issue, state,
        _report_binding.ReportPublication(pr, spec.slug, work.branch, published),
        spec,
    ):
        _owes_the_handoff(state, published)


def _owes_the_handoff(
    state: _pinned_state.PinnedState, published: str,
) -> None:
    """Stage the commit this issue owes a push, or the handoff behind one."""
    _late_approval_state._owes_a_publication(state, published)
