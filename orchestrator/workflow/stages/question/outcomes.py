# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a finished question run left behind, and the park it earns.

Assessing a run publishes nothing, so the caller can apply the outcome's cleanup
policy before the park is asked for. Which outcome earns which park is in
`docs/state-machine.md#_handle_question-label-question` ("`_handle_question`").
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
    messages as _messages,
    usage as _usage,
)
from orchestrator.workflow.stages.question import models as _models, run as _run, state as _state

log = logging.getLogger("orchestrator.workflow")


def _assess_question_outcome(
    run: _models._QuestionRun, question_result: AgentResult,
) -> _models._QuestionOutcome:
    """Inspect a completed agent run in the stage's required order.

    An outcome with no park is a run whose disposition stays unwritten: one never
    invoked, one held by a pause or an unsettled accounting, or one the
    interruption guard takes where the worktree checks ahead of it found no change.
    """
    # A launch that never reached a process is declined ahead of everything: it
    # left nothing in the worktree or the message for what follows to read.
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
    interruption so a killed run whose changes they find still leaves an
    inspection target for the operator. Neither proves the checkout unchanged: a
    commit count or a status that would not read finds nothing. An empty message
    past both is taken for a backend failure.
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
    # One line an item, a newline or a backtick in its path written escaped, so
    # the list keeps the shape the reply reader knows the notice by.
    escaped = [file_path.replace("\n", r"\n").replace("`", r"\`") for file_path in dirty_files]
    files_markdown = _messages._capped_paths(
        escaped, cap=10, joiner="\n", closing="- ... ({} more)", bullet="- ",
    )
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
    _run._park_question(
        run,
        f"{config.HITL_MENTIONS} {_state._NOTICE_RESPONDED}{_messages._as_blockquote(answer)}",
        reason=_state._QUESTION_ANSWER,
    )


def _route_question_outcome(
    run: _models._QuestionRun,
    question_result: AgentResult,
    outcome: _models._QuestionOutcome,
) -> None:
    """Take the park selected by `_assess_question_outcome`."""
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
