# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The verdicts a run's own output gives about the provider behind it.

The `sessions` and `codex_events` parsers answer what the CLI said. This owner answers whether it
said anything of its own: an `API Error: 529 Overloaded` is the provider
refusing to serve the turn, so the text reaching the caller is the refusal
rather than the agent's words. What a stage does with each verdict is in
`docs/state-machine.md#stage-handlers`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from orchestrator.agents import (
    codex_events as _codex_events,
    models as _agent_models,
    sessions as _agent_sessions,
)

# The server-side refusals a retry is the whole recovery for, matched as a
# PREFIX of the normalized final message. Deliberately only the 5xx family and
# the overload the provider names in words: a 4xx is a request this account may
# not make (auth, permission, a payload the model refused) and retrying it
# changes nothing, and a 429 is quota, whose CLI-level phrasings the
# session-limit classifier already routes to "wait for the reset".
_TRANSIENT_PROVIDER_MESSAGE_MARKERS: tuple[str, ...] = (
    "api error: 500",
    "api error: 502",
    "api error: 503",
    "api error: 504",
    "api error: 529",
    "api error: overloaded",
)

# The prefix the CLI prints a provider's HTTP error under, retryable or not.
_PROVIDER_REFUSAL_MARKERS = ("api error:",)

# The `codex_error_info` variant an exhausted account usage limit is coded as.
_CODEX_USAGE_LIMIT_CODE = "usage_limit_exceeded"

# How the provider opens that refusal, for the CLIs that print no code, matched
# as `codex_events.CodexTurnFailure.names` does.
_CODEX_USAGE_LIMIT_MESSAGE_PREFIX = "you've hit your usage limit"

# The same two for a turn the provider's cybersecurity filter stopped.
_CODEX_CYBER_POLICY_CODE = "cyber_policy"
_CODEX_CYBER_POLICY_MESSAGE_PREFIX = "this content was flagged for possible cybersecurity risk"

# The reset the provider names, as it renders it: `try again at Sep 26th, 2026
# 12:09 PM.`, closing the message or one of its sentences.
_CODEX_USAGE_LIMIT_RESET = re.compile(
    r"\btry again at (?P<reset>.+?)(?:\.\s|\.?$)", re.IGNORECASE,
)


def _opens_with(message: Any, markers: tuple[str, ...]) -> bool:
    """True iff `message` OPENS with one of the provider refusals `markers` lists."""
    if not isinstance(message, str):
        return False
    return message.strip().lower().startswith(markers)


def _structured_provider_verdict(
    jsonl_output: str, markers: tuple[str, ...],
) -> bool | None:
    """Return the backend's OWN verdict on a run, or None when it gave none.

    Claude's terminal result event carries `is_error`, which is the only
    signal that separates a provider refusal from an agent that merely wrote
    about one: a successful turn quoting `API Error: 529 Overloaded` back at
    the operator is flagged `is_error: false` and must stay a real answer. A
    stream with no result event, or an older CLI whose result event omits the
    flag, said nothing on the question -- None sends the caller to its own
    fallback rather than letting a missing key read as "healthy".
    """
    terminal_event = _agent_sessions.claude_terminal_result_event(jsonl_output)
    if terminal_event is None or "is_error" not in terminal_event:
        return None
    if terminal_event["is_error"] is not True:
        return False
    return _opens_with(_agent_sessions.claude_result_text(terminal_event), markers)


def is_transient_provider_failure(
    agent_result: _agent_models.AgentResult,
) -> bool:
    """True iff this run ended in a known transient provider refusal.

    The backend's own verdict settles it where `_structured_provider_verdict`
    finds one. Without one, the marker is only honored beside a NON-ZERO
    exit, so a clean run is never reclassified on its prose alone.
    """
    structured_verdict = _structured_provider_verdict(
        agent_result.stdout or "", _TRANSIENT_PROVIDER_MESSAGE_MARKERS,
    )
    if structured_verdict is not None:
        return structured_verdict
    if agent_result.exit_code == 0:
        return False
    return _opens_with(agent_result.last_message, _TRANSIENT_PROVIDER_MESSAGE_MARKERS)


def is_provider_refusal(agent_result: _agent_models.AgentResult) -> bool:
    """Whether this run is classified as ending on a provider refusal, printed as an `API Error:`.

    Wider than `is_transient_provider_failure`: an auth refusal, a rate limit,
    and a request the provider would not take are all turns the agent never
    got to.

    The backend's own verdict settles it where `_structured_provider_verdict`
    finds one. Without one, the prefix alone decides, whatever the exit code: the question's
    costs are lopsided, since a refusal read as an answer drops a human's
    words while an answer read as a refusal hands them over once more, and an
    agent's own final message rarely opens with its provider's error line.
    """
    structured_verdict = _structured_provider_verdict(
        agent_result.stdout or "", _PROVIDER_REFUSAL_MARKERS,
    )
    if structured_verdict is not None:
        return structured_verdict
    return _opens_with(agent_result.last_message, _PROVIDER_REFUSAL_MARKERS)


@dataclass(frozen=True)
class CodexUsageLimitFailure:
    """A Codex run the account's usage limit stopped, as the provider said it.

    `message` is the provider's text verbatim: neither redacted nor bounded,
    so a consumer that publishes it applies both first.
    """

    message: str

    @property
    def reset_time(self) -> str | None:
        """The time the provider named for a retry, or None when it named none.

        Kept as phrased, such as `Sep 26th, 2026 12:09 PM`: the CLI renders
        it in the local time of the host it ran on and names no zone, so a
        parsed instant would claim a precision the text does not carry.
        """
        reset_match = _CODEX_USAGE_LIMIT_RESET.search(self.message)
        return reset_match.group("reset") if reset_match else None


def codex_usage_limit_failure(
    agent_result: _agent_models.AgentResult,
) -> CodexUsageLimitFailure | None:
    """Return the usage-limit stop a Codex run ended on, or None.

    Which turn is asked is `codex_events.codex_turn_failure`'s rule, and which
    errors count as this stop `codex_events.CodexTurnFailure.names`'s.
    """
    turn_failure = _codex_events.codex_turn_failure(agent_result.stdout or "")
    if turn_failure is None or not turn_failure.names(
        _CODEX_USAGE_LIMIT_CODE, _CODEX_USAGE_LIMIT_MESSAGE_PREFIX, agent_result.exit_code,
    ):
        return None
    return CodexUsageLimitFailure(turn_failure.message)


def codex_cyber_policy_failure(
    agent_result: _agent_models.AgentResult,
) -> _codex_events.CodexTurnFailure | None:
    """Return the cybersecurity-filter stop a Codex run ended on, or None.

    Which turn is asked is `codex_events.codex_turn_failure`'s rule, and which
    errors count as this stop `codex_events.CodexTurnFailure.names`'s.

    The failure comes back as the CLI printed it, its code -- None where the
    stream carried the message alone -- and the provider's message verbatim:
    neither redacted nor bounded, so a consumer that publishes or logs it
    applies both first.
    """
    turn_failure = _codex_events.codex_turn_failure(agent_result.stdout or "")
    if turn_failure is None or not turn_failure.names(
        _CODEX_CYBER_POLICY_CODE, _CODEX_CYBER_POLICY_MESSAGE_PREFIX, agent_result.exit_code,
    ):
        return None
    return turn_failure
