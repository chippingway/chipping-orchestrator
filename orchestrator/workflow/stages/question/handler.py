# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One `question` tick, in the order its questions have to be asked.

A closed issue whose record is admitted is finalized first, without spending a run.
The rest runs inside `_question_run_cleanup`, so an exit that raises meets the
scratch checkout's teardown as well. What each outcome keeps, and when a teardown is
withheld, is in `docs/state-machine.md#_handle_question-label-question`
("`_handle_question`").
"""
from __future__ import annotations

import contextlib

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import terminal as _worktree_terminal
from orchestrator.github import pinned_refusal as _pinned_refusal
from orchestrator.github.client import GitHubClient
from orchestrator.workflow.engine import (
    issue_usage as _issue_usage,
    park_watermarks as _park_watermarks,
    record_admission as _record_admission,
    usage as _usage,
)
from orchestrator.workflow.stages.question import models as _models, outcomes as _outcomes, run as _run
from orchestrator.workflow.state import WorkflowLabel


def _teardown_question_worktree(run: _models._QuestionRun) -> None:
    """Ask for the scratch checkout and its branch to go, where the record read now is admitted.

    The branch goes as well because `creation._ensure_worktree` checks an existing
    one out where it stands, not at the current base.
    """
    if not _record_admission.teardown_admitted(run.gh, run.issue):
        return
    _worktree_terminal._cleanup_question_worktree(
        run.spec,
        run.issue.number,
        branch=_worktree_terminal._recorded_branch(
            run.state, run.spec, run.issue.number,
        ),
    )


def _finalize_closed_question(run: _models._QuestionRun) -> bool:
    """Finalize a manually closed Q&A thread without spawning an agent; False on an open issue."""
    if getattr(run.issue, "state", "open") != "closed":
        return False
    run.state.set("question_closed_at", _usage._now_iso())
    run.gh.set_workflow_label(run.issue, WorkflowLabel.DONE)
    # The receipt is posted before the single state write so its comment id is
    # tracked alongside the terminal timestamp.
    _issue_usage._post_issue_usage_verdict(run.gh, run.issue, run.state)
    run.gh.write_pinned_state(run.issue, run.state)
    _teardown_question_worktree(run)
    return True


def _process_question_run(run: _models._QuestionRun) -> None:
    """Take this tick's run and the park its outcome earns, if any.

    The park is bounded (`park_watermarks.bounded_parks`).
    """
    question_result = _run._select_question_run(run)
    if question_result is None:
        return
    outcome = _outcomes._assess_question_outcome(run, question_result)
    # Set the cleanup policy before any park side effect can fail. Unsafe
    # outcomes must preserve the worktree even when posting the park raises.
    run.keep_worktree = outcome.keep_worktree
    if outcome.park_reason is not None:
        with _park_watermarks.bounded_parks(True):
            _outcomes._route_question_outcome(run, question_result, outcome)


def _cleanup_question_run(run: _models._QuestionRun) -> None:
    if run.keep_worktree:
        return
    _teardown_question_worktree(run)


@contextlib.contextmanager
def _question_run_cleanup(run: _models._QuestionRun):
    """Tear down the question worktree once the run finishes, even on error
    (unless the run marked its tree keep-on-inspection, or met a record
    admission refuses, whose artifacts are a human's to dispose of)."""
    try:
        yield
    except _pinned_refusal.RecordRefused:
        run.keep_worktree = True
        raise
    finally:
        _cleanup_question_run(run)


def _handle_question(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue,
) -> None:
    run = _models._QuestionRun.start(gh, spec, issue)
    if _finalize_closed_question(run):
        return
    with _question_run_cleanup(run):
        _process_question_run(run)
