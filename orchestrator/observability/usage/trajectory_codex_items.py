# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one `codex exec --json` stream item normalizes to.

Codex reports its whole operational surface as `item.started` / `item.updated`
/ `item.completed` frames over a small set of typed items, so this owner
decides, per item type, which trajectory step family an item belongs to and
which of its own fields are the invocation and the outcome.

Nothing here fabricates an outcome. A result payload is contributed only by the
frame that actually carries one, which is what leaves a call the stream never
completed visible as an invocation with no result beneath it. What each item type
is recorded as is in the "Trajectory classifier" paragraphs behind
`docs/observability.md#usage-parser-orchestratorobservabilityusage`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Any

from orchestrator.observability.usage import (
    protocol,
    skills_codex,
    trajectory_codex_payloads as _payloads,
)

AGENT_MESSAGE = "agent_message"
COMMAND_EXECUTION = skills_codex.COMMAND_EXECUTION
FILE_CHANGE = "file_change"
MCP_TOOL_CALL = "mcp_tool_call"
REASONING = "reasoning"
TODO_LIST = "todo_list"
WEB_SEARCH = "web_search"

ITEM_COMPLETED = "item.completed"

ACTION = "action"
AGGREGATED_OUTPUT = "aggregated_output"
ARGUMENTS = "arguments"
CHANGES = "changes"
COMMAND = "command"
ERROR = "error"
PLAN_STEPS = "items"
QUERY = "query"
SERVER = "server"
STATUS = "status"
TEXT = "text"
TOOL = "tool"
NAME_SEPARATOR = "."

# A patch reports `in_progress` until it has ended, so these two are the whole
# of what one says about its outcome -- and saying it is what ends it.
TERMINAL_STATUSES = frozenset(("completed", "failed"))

def _agent_message(
    stream_item: dict[str, Any],
    completed: bool,
) -> _payloads.CodexItemPayloads:
    """The agent's own text turn."""
    message = stream_item.get(TEXT)
    spoken = isinstance(message, str) and message
    return _payloads.CodexItemPayloads(
        kind=_payloads.ASSISTANT_MESSAGE,
        call_payload=message if spoken else _payloads.MISSING,
    )


def _command_execution(
    stream_item: dict[str, Any],
    completed: bool,
) -> _payloads.CodexItemPayloads:
    """A shell command: what was run, and the output its completing frame aggregated."""
    command = stream_item.get(COMMAND)
    return _payloads.CodexItemPayloads(
        kind=_payloads.TOOL_CALL,
        name=COMMAND_EXECUTION,
        call_payload=command if isinstance(command, str) else _payloads.MISSING,
        result_payload=(
            stream_item.get(AGGREGATED_OUTPUT, _payloads.MISSING) if completed else _payloads.MISSING
        ),
    )


def _web_search(
    stream_item: dict[str, Any],
    completed: bool,
) -> _payloads.CodexItemPayloads:
    """A web search: the query it ran, and the action its completing frame reports."""
    return _payloads.CodexItemPayloads(
        kind=_payloads.TOOL_CALL,
        name=WEB_SEARCH,
        call_payload=stream_item.get(QUERY, _payloads.MISSING),
        result_payload=(
            stream_item.get(ACTION, _payloads.MISSING) if completed else _payloads.MISSING
        ),
    )


def _mcp_tool_call(
    stream_item: dict[str, Any],
    completed: bool,
) -> _payloads.CodexItemPayloads:
    """An MCP tool call: its arguments, and the result or error it ended on.

    A call that failed reports it either way -- the server's own error
    payload, or a result the server marked as the failure -- so the outcome is
    whichever of the two the frame filled in.
    """
    outcome = stream_item.get(protocol.RESULT_KEY)
    if outcome is None:
        outcome = stream_item.get(ERROR)
    name_parts = [
        part
        for part in (stream_item.get(SERVER), stream_item.get(TOOL))
        if isinstance(part, str) and part
    ]
    return _payloads.CodexItemPayloads(
        kind=_payloads.TOOL_CALL,
        name=NAME_SEPARATOR.join(name_parts) or MCP_TOOL_CALL,
        call_payload=stream_item.get(ARGUMENTS, _payloads.MISSING),
        result_payload=_payloads.MISSING if outcome is None else outcome,
    )


def _file_change(
    stream_item: dict[str, Any],
    completed: bool,
) -> _payloads.CodexItemPayloads:
    """A patch application: the paths it touched and how it ended.

    The change list is recorded as the structure codex reports -- one entry
    per path, each naming the kind of edit that path received -- so a
    downstream walk reaches a path as a field rather than having to read it
    back out of prose.
    """
    status = stream_item.get(STATUS)
    ended = isinstance(status, str) and status in TERMINAL_STATUSES
    return _payloads.CodexItemPayloads(
        kind=_payloads.TOOL_CALL,
        name=FILE_CHANGE,
        call_payload=stream_item.get(CHANGES, _payloads.MISSING),
        result_payload=status if ended else _payloads.MISSING,
    )


def _todo_list(
    stream_item: dict[str, Any],
    completed: bool,
) -> _payloads.CodexItemPayloads:
    """A plan as this frame lists it: a call marked to keep the first one recorded, and on completion the result."""
    plan = stream_item.get(PLAN_STEPS, _payloads.MISSING)
    return _payloads.CodexItemPayloads(
        kind=_payloads.TOOL_CALL,
        name=TODO_LIST,
        call_payload=plan,
        result_payload=plan if completed else _payloads.MISSING,
        keeps_first_call=True,
    )


ItemNormalizer = Callable[[dict[str, Any], bool], _payloads.CodexItemPayloads]
NORMALIZERS: Mapping[str, ItemNormalizer] = MappingProxyType({
    AGENT_MESSAGE: _agent_message,
    COMMAND_EXECUTION: _command_execution,
    FILE_CHANGE: _file_change,
    MCP_TOOL_CALL: _mcp_tool_call,
    TODO_LIST: _todo_list,
    WEB_SEARCH: _web_search,
})


def normalize_item(
    stream_item: dict[str, Any],
    completed: bool,
) -> _payloads.CodexItemPayloads | None:
    """Normalize one item frame, or `None` where there is nothing to normalize.

    An unclaimed item type yields the placeholder rather than nothing, so `None` is
    left to reasoning, whose hidden text no record may carry, and to an item too
    malformed to name a type.
    """
    item_type = stream_item.get(protocol.TYPE)
    if not isinstance(item_type, str) or item_type == REASONING:
        return None
    normalizer = NORMALIZERS.get(item_type)
    if normalizer is None:
        status = stream_item.get(STATUS)
        return _payloads.CodexItemPayloads(
            kind=_payloads.UNSUPPORTED_ITEM,
            name=item_type,
            call_payload=status if isinstance(status, str) else None,
        )
    return normalizer(stream_item, completed)
