# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Classify an agent result that produced no publishable commit and park it.

Session limits, transient provider failures, silent exits, and unfinished
command executions pin a retryable reason and advance the silent streak. Real
questions clear that reason and streak. Each park emits its event and leaves
the state write to the caller. Its reply watermark stops before any unclaimed
human comment from the run.

The reason a record reports may name more than the one the park pins. What each
stop reports, pins, and tells the operator is in
`docs/state-machine.md#_handle_implementing-label-workflowimplementing`.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.agents import provider_failures as _provider_failures
from orchestrator.agents.models import AgentResult
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    agent_diagnostics as _agent_diagnostics,
    comments as _comments,
    guards as _guards,
    messages as _messages,
    park_watermarks as _park_watermarks,
    report_refusal_notices,
)
from orchestrator.workflow.stages.implementing import (
    park_correlation as _park_correlation,
    session_read as _session_read,
    state as _state,
)
from orchestrator.workflow.state import stage_name

log = logging.getLogger("orchestrator.workflow")


def _mark_retryable_park(
    state: PinnedState,
    reason: str = _state._AGENT_SILENT,
    parked: _guards._ParkedRun | None = None,
) -> None:
    """Flag a retryable park, advance the silent-park streak, and keep the floor of the run `parked` names.

    That floor, `pre_implement_sha`, is staged only where the run's starting
    head read, on every route but the dev-fix one, without a recorded PR and
    over no floor already standing, so an intentional retry that returns a
    valid report with no further commit can publish the committed work
    (`unreported_recovery._attributable_failed_run_commit`). Kept for a run
    that committed nothing too, it attributes nothing: the head still stands
    on it.
    """
    count = int(state.get(_state._SILENT_PARK_COUNT) or 0)
    state.set(_pinned_keys.AWAITING_HUMAN, True)
    state.set(_pinned_keys.PARK_REASON, reason)
    state.set(_state._SILENT_PARK_COUNT, count + 1)
    if parked is None:
        return
    if (
        parked.route != _guards._ROUTE_DEV_FIX
        and not state.get(_pinned_keys.PR_NUMBER)
        and parked.before_sha
        and not state.get(_state._PRE_IMPLEMENT_SHA)
    ):
        state.set(_state._PRE_IMPLEMENT_SHA, parked.before_sha)


def _park_session_limit(
    gh: GitHubClient, issue: Issue, state: PinnedState, parked: _guards._ParkedRun
) -> str:
    """Park a session/usage-quota stop as a RETRYABLE session failure; the event reason it reports.

    A run a quota stopped that timed out as well belongs here rather than under
    the timeout's park, which would drop the quota, its reset, and the
    diagnostics the operator waits it out on.

    The pinned `park_reason` stays `agent_silent`, which `/orchestrator
    continue` retries, where a real question's null would refuse that command.

    The notice quotes whatever named the stop. A Claude notice ("You've hit
    your session limit ...") is the final message itself. A quota the failure
    record names left that message empty, so the notice explains the
    exhausted account instead and appends its diagnostics
    (`_format_quota_diagnostics`).
    """
    agent_result = parked.agent_result
    failure = agent_result.terminal_failure
    if failure is not None and failure.quota_exhausted:
        notice = (
            "agent stopped because its account quota is exhausted; no further "
            "work can run on this account until the quota resets, and nothing "
            "here needs your judgment. Once it resets, reply with exactly "
            "`/orchestrator continue` to retry."
            f"{_agent_diagnostics._format_quota_diagnostics(agent_result)}"
        )
        log.warning(
            "issue=#%s agent account quota exhausted; process_exit_code=%s "
            "exit_code=%d quota_reset=%r stderr_tail=%r",
            issue.number, failure.process_exit_code, agent_result.exit_code,
            failure.quota_reset, _agent_diagnostics._stderr_log_tail(agent_result),
        )
    else:
        quoted = _messages._as_blockquote(agent_result.last_message.strip())
        notice = (
            "agent hit a session/usage limit and stopped; retry with "
            f"`/orchestrator continue` once it resets:\n\n{quoted}"
        )
    _comments._post_issue_comment(gh, issue, state, f"{config.HITL_MENTIONS} {notice}")
    _mark_retryable_park(state, parked=parked)
    return "agent_session_limit"


def _park_provider_unavailable(
    gh: GitHubClient, issue: Issue, state: PinnedState, raw: str
) -> str:
    """Park a transient provider refusal as a RETRYABLE session failure; the event reason it reports.

    An `API Error: 529 Overloaded` reaches this stage as an ordinary non-empty
    final message, and posted as a question it would be one the operator cannot
    answer. The comment names the command verbatim because a retry is the whole
    recovery and any other reply would be read as implementation guidance.
    The pinned `park_reason` stays `agent_silent`.
    """
    quoted = _messages._as_blockquote(raw)
    _comments._post_issue_comment(
        gh, issue, state,
        f"{config.HITL_MENTIONS} the model provider is temporarily "
        "unavailable, so the agent stopped before doing any work. Nothing "
        "here needs your judgment: reply with exactly `/orchestrator "
        "continue` to retry this on a fresh session.\n\n"
        f"{quoted}",
    )
    _mark_retryable_park(state)
    return "agent_provider_unavailable"


def _park_real_question(
    gh: GitHubClient, issue: Issue, state: PinnedState, raw: str, note: str,
) -> str:
    """Park a genuine agent clarification question awaiting a human reply; the event reason it reports."""
    quoted = _messages._as_blockquote(raw)
    _comments._post_issue_comment(
        gh, issue, state,
        f"{config.HITL_MENTIONS} agent needs your input to proceed:\n\n{quoted}{note}",
    )
    state.set(_pinned_keys.AWAITING_HUMAN, True)
    # Null tells a later tick this park needs a human's actual guidance, and
    # replaces any stale reason a prior park left behind.
    state.set(_pinned_keys.PARK_REASON, None)
    state.set(_state._SILENT_PARK_COUNT, 0)
    return "agent_question"


def _park_silent_failure(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    agent_result: AgentResult,
) -> str:
    """Park a run with no publishable commit and no message as a silent failure; the event reason it reports.

    It can be a poisoned resume of a session killed mid-stream (e.g. by
    a Claude rate limit) rather than a content question.
    """
    diag = _agent_diagnostics._format_stderr_diagnostics(agent_result, "Agent")
    _comments._post_issue_comment(
        gh, issue, state,
        f"{config.HITL_MENTIONS} agent produced no output (likely a "
        f"session-resume failure); manual intervention needed.{diag}",
    )
    log.warning(
        "issue=#%s agent produced no output; exit_code=%d "
        "timed_out=%s stderr_tail=%r",
        issue.number, agent_result.exit_code, agent_result.timed_out,
        _agent_diagnostics._stderr_log_tail(agent_result),
    )
    _mark_retryable_park(state)
    return _state._AGENT_SILENT


_PARK_EXECUTION_FAILED = _state._PARK_EXECUTION_FAILED


def _park_execution_failure(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    parked: _guards._ParkedRun,
) -> str:
    """Park an unfinished command execution as a RETRYABLE execution failure; the event reason it reports.

    Its partial output is neither accepted as a verified result nor read as a
    clarifying question. The run's floor is `_mark_retryable_park`'s to keep.
    """
    agent_result = parked.agent_result
    diag = _agent_diagnostics._format_stderr_diagnostics(agent_result, "Agent")
    _comments._post_issue_comment(
        gh,
        issue,
        state,
        f"{config.HITL_MENTIONS} agent command execution failed (cancelled or "
        "partial command output was not accepted); retry with "
        f"`/orchestrator continue`.{diag}",
    )
    log.warning(
        "issue=#%s agent command execution failed; exit_code=%d "
        "unfinished_steps=%r stderr_tail=%r",
        issue.number,
        agent_result.exit_code,
        [step.tool_name for step in agent_result.unfinished_steps],
        _agent_diagnostics._stderr_log_tail(agent_result),
    )
    _mark_retryable_park(state, _PARK_EXECUTION_FAILED, parked)
    return _PARK_EXECUTION_FAILED


def _on_question(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    parked: _guards._ParkedRun,
) -> None:
    """Classify what a run with no publishable commit left, park it, report it.

    A quota stop is classified first (`session_read._is_session_limit`). It outranks even
    the structured unfinished-command diagnostic, because a run the account's
    quota stopped is recovered by waiting out the reset whatever it left open.
    An unfinished tool step is next, an execution failure rather than a
    question or silent exit. Then a provider refusal
    (`provider_failures.is_transient_provider_failure`), any other message as a
    real question, and an empty one as a silent exit.
    """
    # Taken before anything is posted: where the post adds no id to this ledger,
    # the watermark stays where it is (`park_watermarks._read_this_far`).
    said_before = _comments._orchestrator_ids(state)
    agent_result = parked.agent_result
    raw = agent_result.last_message.strip()
    if _session_read._is_session_limit(agent_result):
        park_reason = _park_session_limit(gh, issue, state, parked)
    elif agent_result.unfinished_steps:
        park_reason = _park_execution_failure(gh, issue, state, parked)
    elif _provider_failures.is_transient_provider_failure(agent_result):
        park_reason = _park_provider_unavailable(gh, issue, state, raw)
    elif raw:
        park_reason = _park_real_question(
            gh, issue, state, raw, report_refusal_notices.snapshot_placement_note(agent_result),
        )
    else:
        park_reason = _park_silent_failure(gh, issue, state, agent_result)
    _park_watermarks._stamp_read_this_far(gh, issue, state, said_before)
    gh.emit_event(
        "park_awaiting_human",
        issue_number=issue.number,
        stage=stage_name(gh.workflow_label(issue)),
        reason=park_reason,
        **_park_correlation._correlated_fields(state, parked),
    )
