# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pinned-state keys, park reasons, and CLI markers of the developer session.

Every key and park reason here is a value of the pinned comment, which
`docs/contracts.md#c-03-persisted-and-externally-consumed-formats` governs. What
each one means, what writes it, and what an absent one reads as are in
`docs/state-machine.md#pinned-state` ("Pinned state").

Each marker tuple is the set of CLI phrasings one classifier in `session_read`
matches a failed run against.
"""
from __future__ import annotations

from orchestrator.workflow.state import WorkflowLabel

# A session killed mid-stream can keep returning empty results on every later resume.
_SILENT_PARKS_BEFORE_FRESH_SESSION = 2

_CLAUDE_STALE_SESSION_STDERR_MARKERS: tuple[str, ...] = (
    "no conversation found with session id",
    "no conversation found with id",
    "no conversation with session id",
    "conversation not found",
)

_CLAUDE_CONTEXT_OVERFLOW_MARKERS: tuple[str, ...] = (
    "prompt is too long",
    "input is too long",
    "input length and `max_tokens` exceed context limit",
)

_CLAUDE_SESSION_LIMIT_MESSAGE_MARKERS: tuple[str, ...] = (
    "you've hit your session limit",
    "you've hit your usage limit",
    "you've hit your weekly limit",
    "you've hit your 5-hour limit",
    "you've reached your session limit",
    "you've reached your usage limit",
    "you've reached your weekly limit",
    "you've reached your 5-hour limit",
    "claude usage limit reached",
    "claude ai usage limit reached",
)

_DEV_AGENT = "dev_agent"

_DEV_SESSION_ID = "dev_session_id"

_SILENT_PARK_COUNT = "silent_park_count"

_DEV_RESUME_COUNT = "dev_resume_count"

# The developer conversations retired for good on this issue; written by `session_retirement`.
_DEV_SESSION_RETIREMENT = "dev_session_retirement"

_PRE_IMPLEMENT_SHA = "pre_implement_sha"

_AGENT_SILENT = "agent_silent"
_PARK_EXECUTION_FAILED = "agent_execution_failed"

# The stage tag a run is attributed to where its issue carries no label.
_IMPLEMENTING_STAGE = "implementing"

# The label a developer report is recorded under where its road names no other.
_REPORT_ROUTE = WorkflowLabel.IMPLEMENTING
