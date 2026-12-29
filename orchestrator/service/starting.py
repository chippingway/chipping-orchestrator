# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""``start`` and ``restart``: the installed service launched once the local check finds nothing wrong.

The environment and directory the check runs in, what a launch refuses, and
how a launched service is watched are in
`docs/configuration.md#running-under-systemd-user-service` ("Operating").

Until that check passes systemd is asked nothing, not even
whether its manager answers: each problem is printed, and the command exits 1
with the service as it was, a running one still running.
"""
from __future__ import annotations

import getpass
import os
import time
from collections.abc import Callable, Mapping
from functools import partial

from orchestrator.service import checks, systemd
from orchestrator.service.environment import service_environment
from orchestrator.service.lifecycle import ServiceRefusal, act, answered, require_manager
from orchestrator.service.manager_environment import manager_environment
from orchestrator.service.unit_environment import UnitEnvironmentError, unit_environment, unit_working_directory
from orchestrator.service.unit_file import UNIT_NAME, unit_path

START = "start"
RESTART = "restart"

# How long a launched service is watched, in seconds, asked at each of them
# whether it is still active; and how long the whole watch may take, the last
# question's answer included.
_WATCHED_SECONDS = 5
_WATCH_BOUND_SECONDS = 7

_JOURNAL_LINES = 20

# What waits between the questions asked of a launched service, and the
# clock the watch is measured by, in seconds.
Pause = Callable[[float], None]
Clock = Callable[[], float]

_NOT_INSTALLED = (
    "{0} does not exist, so there is no service to {1}; install it with "
    "chipping-orchestrator init"
)
_UNRESOLVED = (
    "{0}; {1} checks the service's environment only as systemd would assemble "
    "it, so it asked systemd nothing: take that out -- settings belong in .env, "
    "tokens in the token files, and any other variable in an Environment= line "
    "of the unit -- or start the service with systemctl --user, which checks "
    "nothing"
)
_UNRELOADED = "; {0} launched nothing, since the manager may still hold a definition other than the one checked"
_NO_PATH = (
    "{0} and its drop-ins leave the service no PATH of their own, so it would "
    "run with the user manager's, which {1} cannot check without asking it; "
    "chipping-orchestrator init writes the unit's, and an empty Environment= "
    "in a drop-in drops it"
)
_RELATIVE_PATH = (
    "{0} and its drop-ins give the service a PATH with an empty or relative "
    "entry, through which an agent would be looked up in whichever issue "
    "worktree it is started in, not where {1} can check it; make every entry "
    "an absolute directory, as chipping-orchestrator init writes them"
)
_UNCHECKED = (
    "chipping-orchestrator {0} left the service as it was: it would not run "
    "until the problems above are repaired"
)
_LEFT = (
    f"{UNIT_NAME} was not seen active through the {_WATCHED_SECONDS} seconds "
    "after systemctl --user {0}: {1}"
)
_NO_STATE = "systemctl --user is-active gave no state ({0})"
_NO_TIME = f"no time was left in the {_WATCH_BOUND_SECONDS}-second watch to ask whether it is active"
_ACTIVE = (
    f"{UNIT_NAME} is active {_WATCHED_SECONDS} seconds after systemctl --user "
    f"{{0}}; follow its journal with: journalctl --user-unit {UNIT_NAME} -f\n"
)


def launch(
    command: str,
    shell: Mapping[str, str],
    *,
    pause: Pause = time.sleep,
    clock: Clock = time.monotonic,
) -> int:
    """Run ``command``, ``start`` or ``restart``, for the service set up from ``shell``; answer its status.

    Only ``HOME`` and ``USER`` are taken from ``shell``; the rest of the
    environment checked is what the user manager's configuration, the unit,
    and its drop-ins set.
    """
    return answered(partial(_launch, command, shell, pause, clock))


def _launch(command: str, shell: Mapping[str, str], pause: Pause, clock: Clock) -> str:
    """Check the setup, then launch the service and watch it stay active."""
    found = _problems(command, shell)
    if found:
        raise ServiceRefusal("\n".join((*found, _UNCHECKED.format(command))))
    require_manager(command)
    act("daemon-reload", advice=_UNRELOADED.format(command))
    # The bound `act` sets covers a stop here too: a restart stops a running
    # service first, and a start waits out a stop already under way.
    try:
        act(command, UNIT_NAME)
    except ServiceRefusal as refused:
        raise ServiceRefusal(_journaled(str(refused))) from refused
    unseen = _unseen(pause, clock)
    if unseen is not None:
        raise ServiceRefusal(_journaled(_LEFT.format(command, unseen)))
    return _ACTIVE.format(command)


def _problems(command: str, shell: Mapping[str, str]) -> list[str]:
    """What the local check finds, run with the environment and in the directory the unit gives the service.

    A ``PATH`` that would find an agent through the directory it is started
    in -- an issue's worktree, not the one the check runs in -- is refused
    before the check.
    """
    environment = _service_environment(command, shell)
    # An empty entry is the working directory, as a relative one is beneath it.
    entries = environment["PATH"].split(os.pathsep)
    if not all(map(os.path.isabs, entries)):
        raise ServiceRefusal(_RELATIVE_PATH.format(unit_path(), command))
    try:
        directory = unit_working_directory(shell.get("USER") or getpass.getuser())
    except UnitEnvironmentError as unresolved:
        raise ServiceRefusal(_UNRESOLVED.format(unresolved, command)) from unresolved
    return checks.service_problems(environment, reach_github=False, working_directory=directory)


def _service_environment(command: str, shell: Mapping[str, str]) -> dict[str, str]:
    """The environment the service runs with as far as its files say, layered as systemd layers it.

    ``shell``'s ``HOME`` and ``USER``, the user manager's own, lie beneath
    what the manager's configuration hands every service, which a user service
    inherits as it is, and those beneath what the unit and its drop-ins set.
    """
    unit = unit_path()
    if not os.path.lexists(unit):
        raise ServiceRefusal(_NOT_INSTALLED.format(unit, command))
    user = shell.get("USER") or getpass.getuser()
    try:
        assigned, inherited = unit_environment(user), manager_environment(user)
    except UnitEnvironmentError as unresolved:
        raise ServiceRefusal(_UNRESOLVED.format(unresolved, command)) from unresolved
    if "PATH" not in assigned:
        raise ServiceRefusal(_NO_PATH.format(unit, command))
    return {**service_environment(shell), **inherited, **assigned}


def _unseen(pause: Pause, clock: Clock) -> str | None:
    """Why the launched service was not seen active through the watch, or ``None`` where it was."""
    started = clock()
    for second in range(1, _WATCHED_SECONDS + 1):
        waited = started + second - clock()
        if waited > 0:
            pause(waited)
        remaining = started + _WATCH_BOUND_SECONDS - clock()
        if remaining <= 0:
            return _NO_TIME
        active = systemd.systemctl("is-active", UNIT_NAME, timeout=remaining)
        if not active.succeeded:
            return _seen(active)
    return None


def _seen(answer: systemd.Completed) -> str:
    """What a service the manager did not answer as active is, as its answer says."""
    state = answer.stdout.strip()
    if state:
        return f"it is {state}"
    return _NO_STATE.format(answer.reason())


def _journaled(why: str) -> str:
    """``why``, followed by the last lines of the service's journal, or by why it has none to show."""
    journal = systemd.journalctl(
        "--user-unit", UNIT_NAME, f"--lines={_JOURNAL_LINES}", "--no-pager", "--quiet",
    )
    if not journal.succeeded:
        return f"{why}; its journal cannot be read ({journal.reason()})"
    written = journal.stdout.rstrip()
    if not written:
        return f"{why}; its journal holds no lines"
    return f"{why}; the last lines of its journal:\n{written}"
