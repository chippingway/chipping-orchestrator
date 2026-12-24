# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which session each role's conversation is locked to, read off pinned state.

Five roles lock a session through the one reader, each under keys of its own
and with its own configured fallback, and they do not read their pins alike:
the discussion reads an empty session id as no session, the late adjudication
reads a pinned command that is not a string as no pin and gets no session id
from this read, and the rest keep any session id that is not None. Every role is
driven here through its own read, so each difference is pinned where the role
asks for it.
"""
from __future__ import annotations

import unittest
from dataclasses import dataclass
from unittest.mock import patch

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import locked_session as _locked_session
from orchestrator.workflow.stages.decomposition import (
    late_run_reading as _late_run_reading,
    session as _decomposer_session,
)
from orchestrator.workflow.stages.discussion import session as _discussion_session
from orchestrator.workflow.stages.implementing import session_read as _dev_session_read
from orchestrator.workflow.stages.question import session as _question_session

_Locked = _locked_session.LockedSession

_CLAUDE = "claude"
_CODEX = "codex"
_LATE = "late"
_DISCUSSION = "discussion"
_DEV_CONFIGURED = _Locked("claude --model dev", _CLAUDE, ("--model", "dev"))
_DECOMPOSER_CONFIGURED = _Locked("codex -m dec", _CODEX, ("-m", "dec"))
_PINNED_SESSION = "sid-pinned"
_UNPARSEABLE = "codex 'unbalanced"
_NOT_TEXT = 5


@dataclass(frozen=True)
class _Role:
    name: str
    read: object
    agent_key: str
    session_key: str
    configured: _locked_session.LockedSession


_ROLES = (
    _Role(
        "developer", _dev_session_read._read_dev_session, "dev_agent", "dev_session_id", _DEV_CONFIGURED,
    ),
    _Role(
        "decomposer", _decomposer_session._read_decomposer_session,
        "decomposer_agent", "decomposer_session_id", _DECOMPOSER_CONFIGURED,
    ),
    _Role(
        "question", _question_session._read_question_session,
        "question_agent", "question_session_id", _DECOMPOSER_CONFIGURED,
    ),
    _Role(
        _DISCUSSION, _discussion_session._locked_discussion_session,
        "discussion_agent", "discussion_session_id", _DECOMPOSER_CONFIGURED,
    ),
    _Role(
        _LATE, _late_run_reading._locked_spec, "late_agent", "late_session_id", _DECOMPOSER_CONFIGURED,
    ),
)

# What each role answers for a session id recorded beside a pinned command:
# None, an empty string, zero, and a real id, in that order.
_RECORDED = (None, "", 0, _PINNED_SESSION)
_KEPT = (None, "", "0", _PINNED_SESSION)
_EMPTY_IS_NONE = (None, None, None, _PINNED_SESSION)
_NEVER_ANSWERED = (None, None, None, None)


def _session_reading(role: _Role) -> tuple:
    if role.name == _LATE:
        return _NEVER_ANSWERED
    return _EMPTY_IS_NONE if role.name == _DISCUSSION else _KEPT


def _refusal(role: _Role, state: PinnedState) -> str:
    """The message `role`'s read of `state` is refused with, or nothing where it answers."""
    try:
        role.read(state)
    except SystemExit as refused:
        return str(refused)
    return ""


class LockedSessionReadTest(unittest.TestCase):

    def setUp(self) -> None:
        for name, configured_value in (
            ("DEV_AGENT_SPEC", _DEV_CONFIGURED.spec),
            ("DEV_AGENT", _DEV_CONFIGURED.backend),
            ("DEV_AGENT_ARGS", _DEV_CONFIGURED.extra_args),
            ("DECOMPOSE_AGENT_SPEC", _DECOMPOSER_CONFIGURED.spec),
            ("DECOMPOSE_AGENT", _DECOMPOSER_CONFIGURED.backend),
            ("DECOMPOSE_AGENT_ARGS", _DECOMPOSER_CONFIGURED.extra_args),
        ):
            configured = patch.object(config, name, configured_value)
            configured.start()
            self.addCleanup(configured.stop)

    def test_each_role_reads_its_own_pair(self) -> None:
        # Every role's pins stand on one issue at once, each under a command
        # of its own: no role is handed another's command or conversation.
        pinned = {}
        for role in _ROLES:
            pinned[role.agent_key] = f"codex --role {role.name}"
            pinned[role.session_key] = f"sid-{role.name}"
        state = PinnedState(state_data=pinned)
        for role in _ROLES:
            with self.subTest(role=role.name):
                self.assertEqual(
                    role.read(state),
                    _Locked(
                        f"codex --role {role.name}", _CODEX, ("--role", role.name),
                        None if role.name == _LATE else f"sid-{role.name}",
                    ),
                )

    def test_no_pinned_command_runs_the_configuration(self) -> None:
        # A session id standing with no command, or beside an empty one, is
        # not part of what the shared reader answers: it returns the configured
        # agent with no session id.
        for role in _ROLES:
            for seeded in (
                {},
                {role.session_key: _PINNED_SESSION},
                {role.agent_key: "", role.session_key: _PINNED_SESSION},
                {role.agent_key: None, role.session_key: _PINNED_SESSION},
            ):
                with self.subTest(role=role.name, seeded=seeded):
                    self.assertEqual(role.read(PinnedState(state_data=seeded)), role.configured)

    def test_how_each_role_reads_its_session_id(self) -> None:
        for role in _ROLES:
            for recorded, session_id in zip(_RECORDED, _session_reading(role), strict=True):
                with self.subTest(role=role.name, recorded=recorded):
                    self.assertEqual(
                        role.read(PinnedState(
                            state_data={role.agent_key: _CLAUDE, role.session_key: recorded},
                        )),
                        _Locked(_CLAUDE, _CLAUDE, (), session_id),
                    )

    def test_a_command_that_is_not_text(self) -> None:
        # The late adjudication reads one as no pin at all; every other role
        # takes its text and refuses it under that role's own key.
        for role in _ROLES:
            with self.subTest(role=role.name):
                state = PinnedState(state_data={role.agent_key: _NOT_TEXT, role.session_key: _PINNED_SESSION})
                if role.name == _LATE:
                    self.assertEqual(role.read(state), role.configured)
                    continue
                self.assertEqual(
                    _refusal(role, state),
                    f"orchestrator: {role.agent_key}='5' first token '5' is invalid; "
                    "expected 'codex', 'claude', or 'agy'",
                )

    def test_an_unparseable_command_names_its_key(self) -> None:
        for role in _ROLES:
            with self.subTest(role=role.name):
                refusal = _refusal(role, PinnedState(state_data={role.agent_key: _UNPARSEABLE}))
                self.assertTrue(
                    refusal.startswith(
                        f"orchestrator: {role.agent_key}={_UNPARSEABLE!r} is not a valid shell-like command spec",
                    ),
                    refusal,
                )

    def test_a_discussion_session_reads_alone(self) -> None:
        # What a plan publication is attributed under: the recorded
        # conversation, whatever command stands beside it, and an empty one is
        # none to attribute to.
        for recorded, session_id in ((_PINNED_SESSION, _PINNED_SESSION), ("", None), (None, None)):
            with self.subTest(recorded=recorded):
                self.assertEqual(
                    _locked_session.recorded_session_id(
                        PinnedState(state_data={"discussion_session_id": recorded}),
                        _discussion_session._DISCUSSION_PINS,
                    ),
                    session_id,
                )


if __name__ == "__main__":
    unittest.main()
