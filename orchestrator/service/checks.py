# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""``check``: whether the service would run, judged in the environment it runs with.

What is checked, and why in a fresh interpreter given the service's own
environment, is in `docs/configuration.md#checking-a-setup`.

The interpreter is the one running this package, with this package's root
first on its path, so it reads the installation that asked rather than
whichever one the environment would find; and it is started with ``-P``, so
Python does not itself put the directory it runs in, which may hold any
module name, on that path.
"""
from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Mapping

from orchestrator.service import paths
from orchestrator.service.environment import service_environment
from orchestrator.service.settings_report import REACH_GITHUB

# What the interpreter runs: this package's root first on the path, then the
# report on the arguments after it.
_REPORT = (
    "import sys; sys.path.insert(0, sys.argv[1]); "
    "from orchestrator.service import settings_report; "
    "settings_report.report(sys.argv[2:])"
)

_READY = (
    "The service can run: its settings resolve, every repository's token "
    "reaches it, and every agent is on its PATH\n"
)
_READY_LOCALLY = (
    "The service can run as far as this host shows: its settings resolve, "
    "every repository has a token, and every agent is on its PATH; GitHub "
    "was not asked\n"
)


def problems(shell: Mapping[str, str], *, reach_github: bool) -> list[str]:
    """What keeps the service set up from ``shell`` from running, a line each.

    Only the service's environment is taken from ``shell``. With
    ``reach_github``, each repository's token is also proved to read it.
    """
    return service_problems(service_environment(shell), reach_github=reach_github)


def service_problems(
    service: Mapping[str, str],
    *,
    reach_github: bool,
    working_directory: str | None = None,
) -> list[str]:
    """What keeps a service running with exactly the environment ``service`` from running, a line each.

    The interpreter runs in ``working_directory``, or where none is given in
    the ``HOME`` of ``service``, as the service's own process does. With neither,
    it runs in the caller's directory.
    """
    directory = working_directory or service.get("HOME")
    try:
        reported = subprocess.run(
            (
                sys.executable, "-P", "-c", _REPORT, str(paths.PACKAGE_ROOT),
                *((REACH_GITHUB,) if reach_github else ()),
            ),
            cwd=directory,
            env=dict(service),
            capture_output=True,
            check=False,
        )
    except OSError as error:
        return [f"the settings cannot be checked from the service's working directory {directory}: {error}"]
    return _read(reported)


def _read(reported: subprocess.CompletedProcess[bytes]) -> list[str]:
    """The problem lines the interpreter reported, or the one why it reported none.

    One that stopped before writing its report is named with the last line of
    its standard error, which for an uncaught error is the error itself.
    """
    try:
        lines = json.loads(reported.stdout) if reported.returncode == 0 else None
    except ValueError:
        lines = None
    if isinstance(lines, list):
        return [str(line) for line in lines]
    said = reported.stderr.decode(errors="replace").strip()
    last = said.splitlines()[-1] if said else ""
    why = f": {last}" if last else ""
    return [f"the settings check stopped before it reported (exit status {reported.returncode}){why}"]


def check(shell: Mapping[str, str], *, reach_github: bool) -> int:
    """Run ``check`` for a service set up from ``shell``, and answer with its status."""
    found = problems(shell, reach_github=reach_github)
    for problem in found:
        sys.stderr.write(f"{problem}\n")
    if found:
        return 1
    sys.stdout.write(_READY if reach_github else _READY_LOCALLY)
    return 0
