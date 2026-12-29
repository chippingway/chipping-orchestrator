# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Composition point for the `chipping-orchestrator` command line.

Each command is a subparser whose `dispatch` default is the function that runs
it, so what `run` composes is imported only once it is the one named.

`run` is the polling process. It reads its options, refuses a launch whose
author allowlist names nobody, settles logging, creates the state one run
carries, and hands that state to the signal handler and to the launch mode the
options name. The two launch modes, the refusals ahead of them, and the claim each
takes on this host are in `docs/architecture.md#process-model`.

The setup and service commands' owners under `orchestrator/service/` load no
configuration in this process, since a setup is what writes one and `check`
reads it in an interpreter of its own, so they are imported with this module.

Of the polling process, the options owner is the only one this module imports
with itself. Every other owner resolves and validates the configuration as it
is imported, so those composed here are named inside a function, once the
command line has been read.

The signal handler is installed before the first GitHub call, so a stop that
arrives during a slow connect gets the same bounded shutdown as any other, and
the scheduler is published on the state as soon as it exists so the same handler
can close the submit path mid-tick. The exit code is the restart's where the
loop asked for one, and otherwise the signal's that stopped the run, or 0.
"""
from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

from orchestrator import __version__
from orchestrator.runtime import options as _options
from orchestrator.service import (
    add_repo_command as _add_repo_command,
    commands as _setup_commands,
    service_commands as _service_commands,
)

if TYPE_CHECKING:
    from orchestrator.runtime.state import RuntimeState

# Spelled out rather than read off `sys.argv[0]`, so both launch forms print
# the same usage, the same version line, and the same `run` form a refused
# flag is answered with.
_PROG = "chipping-orchestrator"


def main(argv: list[str] | None = None) -> int:
    """Run the command the command line names and return its exit code."""
    command_line = sys.argv[1:] if argv is None else argv
    parser = _command_parser(_setup_commands.parser_class(command_line))
    arguments = parser.parse_args(command_line)
    if arguments.dispatch is None:
        parser.print_help()
        return 0
    return arguments.dispatch(arguments)


def _command_parser(parser_class: type[argparse.ArgumentParser]) -> argparse.ArgumentParser:
    """The parser every command is chosen from, with each command beneath it."""
    parser = parser_class(
        prog=_PROG,
        description="GitHub-Issue-driven AI agent workflow.",
    )
    parser.add_argument("--version", action="version", version=f"{_PROG} {__version__}")
    _options.refuse_before_command(parser)
    parser.set_defaults(dispatch=None)
    commands = parser.add_subparsers(title="commands", metavar="<command>")
    run_parser = commands.add_parser(
        _options.COMMAND,
        help="Run the polling process: continuous, one tick, or one cleanup pass.",
        description=(
            "Poll the configured repositories until a signal stops the run. "
            "--once runs a single tick instead, and --cleanup-terminal-artifacts "
            "a single artifact cleanup pass."
        ),
    )
    _options.add_arguments(run_parser)
    run_parser.set_defaults(dispatch=_run)
    _setup_commands.add_commands(commands)
    _add_repo_command.add_command(commands)
    _service_commands.add_commands(commands)
    return parser


def _run(arguments: argparse.Namespace) -> int:
    """Run the launch mode the `run` options name and return its exit code."""
    launch_options = _options.polling_options(arguments)
    from orchestrator.runtime import logs, shutdown, startup, state as _runtime_state

    startup.require_issue_authors()
    logs.configure_logging(launch_options.log_level)
    state = _runtime_state.RuntimeState()
    shutdown.install_signal_handlers(state)
    if launch_options.cleanup_terminal_artifacts:
        return _maintenance_run(state)
    return _polling_run(state, launch_options)


def _polling_run(
    state: RuntimeState,
    launch_options: _options.PollingOptions,
) -> int:
    """Drive the polling loop and answer with the code it ended on.

    The host claim wraps the connect as well as the loop, because a tick can
    start on the pass right after it: a maintenance process may not be part way
    through this host's checkouts while this run is building the clients that
    are about to be handed them.
    """
    from orchestrator.runtime import exclusion, loop, startup

    with exclusion.polling_presence() as host_claim:
        state.host_claim = host_claim
        clients = startup.connect_clients()
        scheduler = startup.create_scheduler()
        state.active_scheduler = scheduler
        with loop.scheduler_drained(state, scheduler):
            restart_exit_code = loop.drive_polling(
                state,
                launch_options,
                clients,
                scheduler,
            )
    if restart_exit_code is not None:
        return restart_exit_code
    return state.signal_exit_code()


def _maintenance_run(state: RuntimeState) -> int:
    """Run one artifact maintenance pass, and poll nothing.

    The scheduler is built for a run that submits nothing to it, because the
    pass is entitled to the same barrier it runs under inside the polling
    process: one code path decides when artifacts may be touched, and a
    one-shot launch that skipped it would be the one caller allowed to act on a
    host it never proved quiet. Building it costs no worker thread: none starts
    until something is submitted.

    The clients are connected BEFORE the host is claimed, so a connect that
    waits out a rate limit keeps no other process waiting for this host.
    """
    from orchestrator.runtime import artifacts, exclusion, loop, startup

    clients = startup.connect_read_only_clients()
    with exclusion.artifact_exclusivity() as host_claim:
        if not host_claim.taken:
            return state.signal_exit_code()
        state.host_claim = host_claim
        scheduler = startup.create_scheduler()
        state.active_scheduler = scheduler
        with loop.scheduler_drained(state, scheduler):
            artifacts.run_maintenance_pass(state, clients, scheduler)
    return state.signal_exit_code()
