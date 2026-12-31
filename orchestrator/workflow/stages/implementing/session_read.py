# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the pinned state says about the dev session, and what a run's text says
about its health.

None of these may act: each returns a value or a verdict its caller disposes.
Each of the three classifiers looks in what the run returned for the marks of one
failure: a session GC'd, a transcript past the context window, an account out of quota.
"""
from __future__ import annotations

from orchestrator.agents.models import AgentResult
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import locked_session as _locked_session
from orchestrator.workflow.stages.implementing import state as _state

# The developer's own pair: a conversation id under any other key is neither
# resumed nor given a backend.
_DEV_PINS = _locked_session.SessionPins(
    agent_key=_state._DEV_AGENT,
    session_key=_state._DEV_SESSION_ID,
)


def _read_dev_session(state: PinnedState) -> _locked_session.LockedSession:
    """Return the dev session an issue is locked to: its pinned command, parsed, and the conversation it resumes.

    Any pinned session id but None is kept. With no `dev_agent` pinned -- the issue has
    never been spawned, or a late restart dropped the pin with its cycle -- this is the
    current `DEV_AGENT` command with no session id, whatever else the comment carries.
    What pinning the full command protects is in
    `docs/workflow.md#in-flight-session-lock--pinned-full-spec-until-the-session-ends`.
    """
    return _locked_session.read_locked_session(
        state, _DEV_PINS, _locked_session.configured_developer(),
    )


def _pinned_session_id(state: PinnedState) -> str | None:
    """The conversation id `dev_session_id` holds, whether or not `_read_dev_session` resolves it.

    That read resolves the pin only under a pinned `dev_agent`, so a pin
    standing without one would be hidden from it while still on the comment.
    """
    pinned = state.get(_state._DEV_SESSION_ID)
    return str(pinned) if pinned else None


def _recovered_dev_result(state: PinnedState) -> AgentResult:
    """The result commits a tick takes up in place of a run are handed on under: the dev session's, invoking nothing."""
    return AgentResult(
        session_id=_read_dev_session(state).session_id,
        last_message="(orchestrator restart: pushing previously committed work)",
        exit_code=0,
        timed_out=False,
        stdout="",
        stderr="",
        invoked=False,
    )


def _is_stale_session_failure(
    backend: str, agent_result: AgentResult,
) -> bool:
    """Whether a claude run's stderr carries a stale-session marker.

    Only claude is matched today: codex's resume CLI does not expose a
    comparable stable stderr marker, so codex still relies on the silent-
    park-count fallback.
    """
    if backend != "claude":
        return False
    stderr = (agent_result.stderr or "").lower()
    if not stderr:
        return False
    return any(marker in stderr for marker in _state._CLAUDE_STALE_SESSION_STDERR_MARKERS)


def _is_context_overflow_failure(
    backend: str, agent_result: AgentResult,
) -> bool:
    """Whether a claude run's last message or stderr carries a context-overflow marker.

    Whether the run resumed anything is not asked here (`fresh_retry.FreshRetry.needed`). Only claude is matched, as
    for a stale session (`_is_stale_session_failure`). The marker is checked as a PREFIX of the
    stripped, lowercased last agent message -- so an agent that merely
    mentions the phrase mid-answer is not misclassified -- and as a substring
    of stderr, where the CLI may print the same diagnostic when it produces
    no result event at all.
    """
    if backend != "claude":
        return False
    msg = (agent_result.last_message or "").strip().lower()
    if any(msg.startswith(marker) for marker in _state._CLAUDE_CONTEXT_OVERFLOW_MARKERS):
        return True
    stderr = (agent_result.stderr or "").lower()
    return any(marker in stderr for marker in _state._CLAUDE_CONTEXT_OVERFLOW_MARKERS)


def _is_session_limit(agent_result: AgentResult) -> bool:
    """Whether the run is recognized as stopped on an exhausted account quota.

    Two channels are read, and a Codex stream's own failure event is neither. A
    backend that keeps a failure record names it there
    (`terminal_failure.quota_exhausted`), which is trusted whatever the run left
    beside it -- an empty final message or an unfinished tool step
    included. Otherwise the stop is a Claude session-, usage-, weekly-, or
    five-hour-quota notice ("You've hit your session limit ...", "You've hit
    your 5-hour limit ...") returned as the final message, matched as a PREFIX
    of the normalized message so a dev reply that merely mentions a limit
    mid-answer is not caught -- backend-agnostic on purpose, since the
    phrasings are distinctive enough that a non-Claude backend echoing them
    would still be a quota stop.
    """
    failure = agent_result.terminal_failure
    if failure is not None and failure.quota_exhausted:
        return True
    msg = (agent_result.last_message or "").strip().lower().replace("’", "'")
    return any(
        msg.startswith(marker) for marker in _state._CLAUDE_SESSION_LIMIT_MESSAGE_MARKERS
    )
