# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One `question` tick, in the order its questions have to be asked.

The closed-issue finalize is read first and outranks everything below it: a
human closing the thread is the answer, so there is nothing left for an agent to
say and the tick reaches that conclusion without spending a run.

Everything else runs inside the teardown context, and that context is why both
worktree teardowns live on this owner. The question stage never pushes, so the
per-issue checkout is scratch space that has to disappear on every safe exit --
including the ones that raise, which is what wrapping the run in a context
manager buys -- save the one that meets a pinned record admission refuses
(`pinned_refusal.RecordRefused`, which a human's edit since the dispatch read
the record can leave): that issue's checkout and branch are kept for the human
who disposes of the record, as everything else it holds is -- and both
teardowns read the record again before they run, so a refusal no raise
carried, or a read that fails, keeps them too. Setting `keep_worktree` from
the assessment BEFORE the park is published is the other half: an unsafe
outcome's tree survives even when posting its comment fails.
The order is load-bearing in both directions -- tearing down too eagerly
destroys the evidence an operator was parked to inspect, and tearing down too
late leaves a stale checkout that a later `question` -> `implementing` relabel
would restore.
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
    """Remove the scratch checkout and the branch it sits on, unless the record reads refused, or unreadable, now.

    The record is asked at the teardown itself
    (`record_admission.teardown_admitted`) on both roads here -- the closed
    finalize and the run's exit: a human's edit can land behind the last write
    either road made, and a guarded commit refused over one mid-run answers
    rather than raises, so how the road ended proves nothing about the record.

    The branch is the one the record names rather than the live resolver's
    reading of it, and the teardown deletes it only where it is the issue's
    current-layout name; any other pinned name is left for manual disposition,
    and no derived name is deleted in its place.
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
    """Finalize a manually closed Q&A thread without spawning an agent."""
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
    """Run the agent and park on what it left.

    Every park here follows that run, so all of them are bounded
    (`park_watermarks.bounded_parks`): the thread is recorded read through the
    notice only where nothing but our own comments stands between it and the
    mark. A reply written while the agent was out sits below the notice, and
    a park that recorded the notice's id would have every later read skip it.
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
