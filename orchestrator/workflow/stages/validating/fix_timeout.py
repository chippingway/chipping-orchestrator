# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Track the developer report a reviewer-requested fix can owe after a timeout."""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.git.worktrees import creation as _worktrees
from orchestrator.github import comments as _github_comments
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    comments as _comments,
    pinned_commit_models as _pin,
    report_commits as _commits,
    report_delivery as _report_delivery,
)
from orchestrator.workflow.stages.validating import (
    drift_reports as _drift_reports,
    models as _models,
    state as _state,
    stranded as _stranded,
)
from orchestrator.workflow.state import WorkflowLabel

_NOTICE_LEDGER = _commits.ReportWrite(owned=frozenset((_comments._ORCH_COMMENT_IDS,)), decided_on=frozenset())


def is_requested_fix(state: PinnedState, stage: WorkflowLabel | None) -> bool:
    """The reviewer-requested fix has no pending_fix_at bookmark for human PR feedback."""
    return stage == WorkflowLabel.FIXING and state.get("pending_fix_at") is None


def candidate_after_run(
    spec: _config_models.RepoSpec, issue: Issue, state: PinnedState, run: _models._DevFixRun,
) -> str | None:
    """Return the post-run HEAD when both readings exist.

    With either reading missing, return the proved stranded commit, "" for
    a branch proved in sync, or None when recovery must check again.
    """
    if run.before_sha:
        after = _verification_probes._head_sha(run.worktree) if run.after_sha is None else run.after_sha
        if after:
            return after
    evidence = _stranded._stranded_evidence(spec, run.worktree, state, issue)
    if evidence.stranded:
        return evidence.candidate
    return "" if evidence.settled else None


def debt_recorded(state: PinnedState) -> bool:
    """Whether the fix is marked both undescribed and owed a report."""
    return bool(state.get(_report_delivery.UNREPORTED_WORK) and state.get(_report_delivery.OWED_REPORT))


def mark_work(state: PinnedState, before: str, candidate: str | None) -> bool:
    """Stage the report debt once when the timed-out fix moved HEAD."""
    if not candidate or candidate == before or debt_recorded(state):
        return False
    _drift_reports._owes_the_undescribed(state)
    return True


def record_discovered_work(
    gh: GitHubClient, issue: Issue, state: PinnedState, before: str, candidate: str,
) -> bool:
    """Confirm any newly discovered debt before clearing the timeout or resuming its developer."""
    commit = _commits.ReportCommit(gh, issue, state)
    staged = commit.staging()
    if not mark_work(staged, before, candidate):
        return True
    debt = _commits.ReportWrite(
        owned=frozenset((_report_delivery.UNREPORTED_WORK, _report_delivery.OWED_REPORT)),
    ).deciding_on(_state._PRE_DEV_FIX_SHA, _state._PARK_REASON, "awaiting_human", "pending_fix_at").on_the_publication()
    return commit.lands(staged, debt).status is _pin.CommitStatus.COMMITTED


def inspect_parked_fix(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState, thread: tuple | None = None,
) -> bool:
    """Discover timeout debt. A pending reply also gets a notice when its checkout needs repair.

    A debt already recorded lets the reply resume its developer in the
    admitted checkout even where the branch reading did not return -- a
    remote that would not answer the fetch, say: the work the debt is about
    is known, and publication still proves the remote head, the lease, and a
    clean tree before anything is pushed.
    """
    before = state.get(_state._PRE_DEV_FIX_SHA)
    unanchored = before is None and state.get(_state._PARK_REASON) != _state._REASON_AGENT_TIMEOUT
    if unanchored or not is_requested_fix(state, gh.workflow_label(issue)):
        return True
    before = "" if before is None else before
    worktree = _worktrees._retained_checkout(spec, issue.number, rebasing=True)
    if worktree is None or not isinstance(before, str):
        detail = (
            "Restore the missing issue checkout on the poller host." if worktree is None
            else "Repair the invalid `pre_dev_fix_sha` in the pinned state."
        )
        _announce_hold(gh, issue, state, thread, detail)
        return False
    evidence = _stranded.branch_position(spec, worktree, state, issue)
    if evidence.stranded:
        return record_discovered_work(gh, issue, state, before, evidence.candidate)
    if evidence.unread:
        return debt_recorded(state)
    if evidence.refusal:
        detail = f"Reconcile the issue checkout with the pull request because {evidence.refusal}."
        _announce_hold(gh, issue, state, thread, detail)
    return evidence.settled


def _announce_hold(gh: GitHubClient, issue: Issue, state: PinnedState, thread: tuple | None, detail: str) -> None:
    """Read back this park's notice without advancing past the reply that triggered it."""
    if thread is None:
        return
    notice = f"The timed-out fix is waiting to resume. {detail} Your reply will be retried automatically."
    posted = _comments._with_orch_marker(notice)
    since_park = gh.comments_after(issue, state.get("last_action_comment_id"), comments=thread)
    if _github_comments.carries_own_marker(since_park, posted, bot_login=gh._bot_login):
        return
    commit = _commits.ReportCommit(gh, issue, state)
    staged = commit.staging()
    _comments._post_issue_comment(gh, issue, staged, notice)
    commit.lands(staged, _NOTICE_LEDGER)
