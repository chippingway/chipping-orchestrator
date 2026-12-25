# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a finished question run left behind, in the order that matters.

The live pause comes first and writes nothing, because every mutation below it
-- the timestamp, the session id already retained, the reply consumed -- has
to replay identically on the next active tick. The run's usage is no part of
that: it was accounted as the run returned, at the tracked boundary
(`usage._run_agent_tracked`), a killed or timed-out run's included, and an
answer held here buys no replay by it. A run whose accounting stayed
unresolved is held beside the pause, since its disposition writes the state
that accounting is laid on. Then the timeout, which keeps its worktree: a
killed run may have been mid-edit.

Everything after that is the read-only contract. New commits and a dirty tree
are inspected BEFORE interruption and before the answer, so a run that wrote
despite the prompt parks on what it wrote rather than on what it said -- an
operator needs the tree to look at, and the implementing stage's relabel guard
needs the `question_*` reason to refuse shipping those changes as dev work. Only
a clean tree gets to be an answer, and an empty message on a clean tree is a
backend failure wearing an answer's clothes, which is why that park is the one
carrying stderr diagnostics.

A launch that never became a process is the exception to that ordering, and it
comes before even the pause. There is no tree reading it can be blamed for: a
checkout dirty from some earlier run is not its doing, and a `question_dirty`
park in its name would overwrite the durable park the refusal itself took.

Assessment and routing are split because the park has to be selected before any
of it is published: the cleanup policy the outcome carries is applied by the
caller first, so an exception while posting the park comment still leaves the
right tree on disk.
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.agents.models import AgentResult
from orchestrator.git.verification import status as _worktree_status
from orchestrator.git.worktrees import creation as _worktree_creation, paths as _worktree_paths
from orchestrator.workflow.engine import (
    agent_diagnostics as _agent_diagnostics,
    guards as _guards,
    usage as _usage,
)
from orchestrator.workflow.stages.question import models as _models, run as _run, state as _state

log = logging.getLogger("orchestrator.workflow")


def _assess_question_outcome(
    run: _models._QuestionRun, question_result: AgentResult,
) -> _models._QuestionOutcome:
    """Inspect a completed agent run in the stage's required order."""
    # A launch that never reached a process is declined ahead of everything,
    # because everything below reads a worktree or a message for what THIS run
    # left -- and it left nothing. The refusal has already been recorded
    # wherever it was decided.
    if _guards._ignore_if_never_invoked(run.issue, question_result):
        return _models._QuestionOutcome(None, run.keep_worktree)

    # A live pause must leave every in-memory session and watermark mutation
    # unpersisted so the next active tick can replay the same durable state;
    # so must a run whose accounting is unresolved.
    if question_result.unaccounted or _guards._paused_during_agent_run(run.gh, run.issue):
        return _models._QuestionOutcome(None, run.keep_worktree)

    run.state.set("last_question_at", _usage._now_iso())

    if question_result.timed_out:
        return _models._QuestionOutcome(_state._QUESTION_TIMEOUT, True)

    return _assess_question_worktree(run, question_result)


def _assess_question_worktree(
    run: _models._QuestionRun, question_result: AgentResult,
) -> _models._QuestionOutcome:
    """Classify a completed, non-timeout run from its worktree and answer.

    Read-only violations (new commits / dirty tree) take precedence over
    interruption so a killed run that changed the tree still leaves an
    inspection target for the operator.
    """
    worktree = _worktree_paths._worktree_path(run.spec, run.issue.number)
    if _worktree_creation._has_new_commits(run.spec, worktree):
        return _models._QuestionOutcome(_state._QUESTION_COMMITS, True)

    dirty_files = tuple(
        _worktree_status._worktree_dirty_files(worktree),
    )
    if dirty_files:
        return _models._QuestionOutcome(
            _state._QUESTION_DIRTY, True, dirty_files=dirty_files,
        )

    if _guards._ignore_if_interrupted(run.issue, question_result):
        return _models._QuestionOutcome(None, run.keep_worktree)

    answer = (question_result.last_message or "").strip()
    if answer:
        return _models._QuestionOutcome(
            _state._QUESTION_ANSWER, False, answer=answer,
        )
    return _models._QuestionOutcome(_state._QUESTION_SILENT, False)


def _park_dirty_question(
    run: _models._QuestionRun, dirty_files: tuple[str, ...],
) -> None:
    # One line an item, and no backtick in it but an escaped one, a path git
    # hands back with either in it included, so the list keeps the shape the
    # reply reader knows the notice by.
    shown_files = [
        file_path.replace("\n", r"\n").replace("`", r"\`") for file_path in dirty_files[:10]
    ]
    display_lines = [f"- `{file_path}`" for file_path in shown_files]
    hidden_count = len(dirty_files) - len(shown_files)
    if hidden_count:
        display_lines.append(f"- ... ({hidden_count} more)")
    files_markdown = "\n".join(display_lines)
    _run._park_question(
        run,
        f"{config.HITL_MENTIONS} {_state._NOTICE_LEFT}"
        f"{len(dirty_files)}{_state._NOTICE_LEFT_TAIL}\n\n{files_markdown}",
        reason=_state._QUESTION_DIRTY,
    )


def _park_silent_question(
    run: _models._QuestionRun, question_result: AgentResult,
) -> None:
    diagnostics = _agent_diagnostics._format_stderr_diagnostics(
        question_result, _state._DIAGNOSTICS_LABEL,
    )
    _run._park_question(
        run,
        f"{config.HITL_MENTIONS} {_state._NOTICE_SILENT}{diagnostics}",
        reason=_state._QUESTION_SILENT,
    )
    log.warning(
        "issue=#%s question agent produced no output; "
        "exit_code=%d timed_out=%s stderr_tail=%r",
        run.issue.number,
        question_result.exit_code,
        question_result.timed_out,
        _agent_diagnostics._stderr_log_tail(question_result),
    )


def _park_answered_question(run: _models._QuestionRun, answer: str) -> None:
    quoted_lines = answer.replace("\n", "\n> ")
    _run._park_question(
        run,
        f"{config.HITL_MENTIONS} {_state._NOTICE_RESPONDED}{quoted_lines}",
        reason=_state._QUESTION_ANSWER,
    )


def _route_question_outcome(
    run: _models._QuestionRun,
    question_result: AgentResult,
    outcome: _models._QuestionOutcome,
) -> None:
    """Persist the park selected by `_assess_question_outcome`."""
    if outcome.park_reason == _state._QUESTION_TIMEOUT:
        _run._park_question(
            run,
            f"{config.HITL_MENTIONS} {_state._NOTICE_TIMED_OUT}"
            f"{config.AGENT_TIMEOUT}{_state._NOTICE_TIMED_OUT_TAIL}",
            reason=_state._QUESTION_TIMEOUT,
        )
        return
    if outcome.park_reason == _state._QUESTION_COMMITS:
        _run._park_question(
            run,
            f"{config.HITL_MENTIONS} {_state._NOTICE_COMMITTED}",
            reason=_state._QUESTION_COMMITS,
        )
        return
    if outcome.park_reason == _state._QUESTION_DIRTY:
        _park_dirty_question(run, outcome.dirty_files)
        return
    if outcome.park_reason == _state._QUESTION_SILENT:
        _park_silent_question(run, question_result)
        return
    _park_answered_question(run, outcome.answer)
