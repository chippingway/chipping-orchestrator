# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A stand-in Docker CLI put ahead of the session's on `PATH`, for checks
whose questions to the daemon a script answers."""
from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.repository import analytics_db_test_support as analytics

_DOCKER = "docker"
_EXECUTABLE = 0o755


def fake_docker(enter: Callable, script: str) -> str:
    """A PATH that finds `script` as the Docker CLI, in a directory `enter` removes, ahead of the session's.

    `enter` is a case's `enterContext`. `REAL` in `script` is replaced by the
    real CLI's path, so the stand-in can hand what it does not answer to it.
    """
    directory = Path(enter(TemporaryDirectory()))
    fake = directory / _DOCKER
    fake.write_text(script.replace("REAL", str(analytics.DOCKER)), encoding="utf-8")
    fake.chmod(_EXECUTABLE)
    return f"{directory}{os.pathsep}{os.environ['PATH']}"
