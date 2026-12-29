# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Agent run options, result models, the identity of the process a result came from and whether its accounting is
unresolved, and unfinished-step and terminal-failure diagnostics."""
from __future__ import annotations

import signal
from dataclasses import dataclass
from typing import NamedTuple

from orchestrator import config
from orchestrator.observability.usage.agy_events import ToolLifecycle
from orchestrator.observability.usage.metrics import UsageMetrics


@dataclass(frozen=True)
class TerminalFailure:
    """How a backend's failed run ended, read from its failure channels rather than `last_message`.

    Which backend fills it, and what each field holds, are in
    `docs/architecture.md#agent-subprocess-agentsrunnerrun_agent` ("Antigravity
    command").
    """

    process_exit_code: int | None
    status: str | None = None
    error: str = ""
    quota_exhausted: bool = False
    quota_reset: str | None = None


@dataclass(frozen=True)
class AgentInvocation:
    """Which actual process invocation one result came from, as its usage is accounted by.

    Minted by the tracked spawn once for each result the runner returns to it,
    for the reason `workflow/engine/invocations.py` gives.

    `repo`, `issue`, `comment`, and `cycle` name the record the invocation
    belongs to -- the repository and issue whose pinned comment charged it,
    that comment's id, and the workflow cycle it was on: 0 where it named
    none, and None where the identity it carried was unreadable, which no
    record's cycle ever matches. `ordinal` is the lifetime charge the process
    was started under. `nonce` is random, so two
    invocations stay distinct even where a damaged count hands them one
    ordinal.
    """

    repo: str
    issue: int
    comment: int | None
    cycle: int | None
    ordinal: int
    nonce: str


@dataclass
class AgentResult:
    """Normalized outcome returned by any supported agent backend."""

    session_id: str | None
    last_message: str
    exit_code: int
    timed_out: bool
    stdout: str
    stderr: str
    interrupted: bool = False
    usage: UsageMetrics | None = None
    # False says no process was invoked for this result. True, the default,
    # proves nothing by itself. Which results carry each is in
    # `docs/architecture.md#agent-subprocess-agentsrunnerrun_agent`.
    invoked: bool = True
    # Unfinished tool steps reported by a backend's lifecycle reducer (such
    # as Antigravity tool lifecycles where active commands remained when a
    # terminal envelope was emitted). Empty for completed or non-AGY runs.
    unfinished_steps: tuple[ToolLifecycle, ...] = ()
    # The failure diagnostics a backend read off a run it normalized to a
    # failure. None for successful runs and for backends that keep no such
    # record.
    terminal_failure: TerminalFailure | None = None
    # The process invocation this result came from, stamped by the tracked
    # spawn once a charged process returns, and None otherwise.
    invocation: AgentInvocation | None = None
    # Whether the tracked spawn's accounting of this result is unresolved:
    # its checkpoint was refused, or sent and never confirmed.
    unaccounted: bool = False
    # The reply with its line breaks as the backend wrote them, where
    # `last_message` is that text read with universal newlines; None where
    # the backend keeps no other spelling.
    original_message: str | None = None


@dataclass(frozen=True)
class AgentRunOptions:
    """Optional controls shared by fresh agent runs and session resumes."""

    resume_session_id: str | None = None
    extra_env: dict[str, str] | None = None
    timeout: int | None = None
    extra_args: tuple[str, ...] = ()

    @property
    def timeout_seconds(self) -> int:
        return self.timeout or config.AGENT_TIMEOUT


class SubprocessResult(NamedTuple):
    """Captured process streams and termination classification."""

    stdout: str
    stderr: str
    exit_code: int
    timed_out: bool
    interrupted: bool


_SHELL_SIGNAL_EXIT_BASE = 128
_INTERRUPTED_EXIT_CODES = frozenset((
    -signal.SIGTERM,
    -signal.SIGKILL,
    _SHELL_SIGNAL_EXIT_BASE + signal.SIGTERM,
    _SHELL_SIGNAL_EXIT_BASE + signal.SIGKILL,
))


def is_signal_interrupted(agent_result: AgentResult) -> bool:
    """True when `agent_result` is marked interrupted, did not time out, and
    carries a SIGTERM or SIGKILL exit code: -15 or -9, or the shell's 143 or
    137."""
    if getattr(agent_result, "timed_out", None) is True:
        return False
    if not getattr(agent_result, "interrupted", False):
        return False
    exit_code = getattr(agent_result, "exit_code", None)
    if not isinstance(exit_code, int):
        return False
    return exit_code in _INTERRUPTED_EXIT_CODES


def is_shutdown_sweep_interrupted(agent_result: AgentResult) -> bool:
    """True when `agent_result` reads as a shutdown interruption, a launch refused before the spawn included.

    A process-signal interruption (SIGTERM/SIGKILL or shell-signal return code)
    is read as a shutdown sweep kill whether or not its partial output
    happened to contain active tool steps. For backend cancellations (e.g. AGY
    CANCELED/INTERRUPTED statuses with normal process exit codes), only runs
    without structured unfinished tool steps are ignored as interruptions; runs
    carrying structured unfinished steps are execution failures that must
    proceed to disposition. So is a backend cancellation whose failure record
    names an exhausted account quota: the CLI stopped itself on the quota, and
    ignored as a shutdown it would leave the issue unparked for the next tick
    to spend another run on. Timed-out runs are never shutdown interruptions.
    """
    if getattr(agent_result, "timed_out", None) is True:
        return False
    if not getattr(agent_result, "interrupted", False):
        return False
    if is_signal_interrupted(agent_result):
        return True
    failure = getattr(agent_result, "terminal_failure", None)
    if isinstance(failure, TerminalFailure) and failure.quota_exhausted:
        return False
    unfinished = getattr(agent_result, "unfinished_steps", ())
    return not (isinstance(unfinished, (tuple, list)) and bool(unfinished))
