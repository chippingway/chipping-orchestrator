# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The agent session a role's conversation is locked to, read back off pinned state.

A role that resumes a conversation pins the full command it first ran under
-- backend AND arguments -- and the session id that run handed back, because a
session id means something only to the CLI that issued it and a configuration
flip between two ticks must not move a live conversation onto a backend or an
argument set that never ran on the issue. Each role pins under keys of its own
(`SessionPins`) and falls back to its own configured agent (`configured`), so
the developer's, the decomposer's, the question's, the discussion's, and the
late adjudication's locks stay independent on the same issue; what they share
is the one reading here (`read_locked_session`) and the one record it answers
with (`LockedSession`).

A pinned command is parsed again through `config._parse_agent_spec` under the
role's own agent key, so a pin that does not parse is refused with the same
abort a bad setting gets at import, naming the key it was read from. A plain
backend value (`"codex"` / `"claude"`) is a current command like any other and
parses to `(backend, ())`. Only an issue that pinned no command falls through
to the configured agent, and the reader answers no session id with it.

The roles do not read their pins alike, and nothing here smooths that over.
`SessionPins` carries each difference as a field the role sets: whether a
pinned command that is not a string reads as no pin at all, whether an empty
session id reads as no session, and whether the role's read answers a session
id at all.
"""
from __future__ import annotations

from dataclasses import dataclass

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState


@dataclass(frozen=True)
class LockedSession:
    """The command a role's next run uses, parsed, and the conversation it resumes.

    `spec` is the full command string, the one a caller pins verbatim before
    its spawn so a run that hands back no session id still leaves the role's
    command recorded. `session_id` is None where there is no conversation to
    resume.
    """

    spec: str
    backend: str
    extra_args: tuple[str, ...]
    session_id: str | None = None


@dataclass(frozen=True)
class SessionPins:
    """The pinned keys one role locks its session under, and how it reads them.

    `agent_key` names the pinned command and is the key a command that does
    not parse is refused under. `session_key` names the pinned session id;
    None is a role whose read answers no session id. `text_command_only`
    reads a pinned command that is not a string as no pin, so the role falls
    through to its configured agent; otherwise any truthy value is taken as
    the command's text. `empty_session_is_none` reads a falsy session id as
    no session; otherwise every value but None is kept as its text.
    """

    agent_key: str
    session_key: str | None = None
    text_command_only: bool = False
    empty_session_is_none: bool = False


def read_locked_session(
    state: PinnedState, pins: SessionPins, configured: LockedSession,
) -> LockedSession:
    """The session `state` locks the role `pins` describes to, or `configured` where it pinned no command.

    `configured` is the role's agent as configured now, with no session id:
    what an issue that never spawned the role runs under, and pins.
    """
    stored = state.get(pins.agent_key)
    if pins.text_command_only and not isinstance(stored, str):
        stored = None
    if not stored:
        return configured
    command = str(stored)
    backend, extra_args = config._parse_agent_spec(pins.agent_key, command)
    return LockedSession(
        spec=command,
        backend=backend,
        extra_args=extra_args,
        session_id=recorded_session_id(state, pins),
    )


def recorded_session_id(state: PinnedState, pins: SessionPins) -> str | None:
    """The session id `state` records under `pins`, read whether or not a command is pinned beside it."""
    if pins.session_key is None:
        return None
    recorded = state.get(pins.session_key)
    if recorded is None or (pins.empty_session_is_none and not recorded):
        return None
    return str(recorded)


def configured_developer() -> LockedSession:
    """The `DEV_AGENT` command as configured now, with no session."""
    return LockedSession(
        spec=config.DEV_AGENT_SPEC,
        backend=config.DEV_AGENT,
        extra_args=config.DEV_AGENT_ARGS,
    )


def configured_decomposer() -> LockedSession:
    """The `DECOMPOSE_AGENT` command as configured now, with no session.

    The fallback of every role that borrows the decomposer's agent: the
    decomposer itself, the question and discussion stages, and the late
    adjudication.
    """
    return LockedSession(
        spec=config.DECOMPOSE_AGENT_SPEC,
        backend=config.DECOMPOSE_AGENT,
        extra_args=config.DECOMPOSE_AGENT_ARGS,
    )
