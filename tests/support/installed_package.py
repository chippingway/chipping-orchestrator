# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A copy of this checkout's package laid out the way a wheel installs it."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

# `tests/support/` is two levels beneath the repository root.
_REPO_ROOT = Path(__file__).resolve().parents[2]

_LAUNCH_TIMEOUT_SECONDS = 120


def installed_copy(site_packages: Path) -> Path:
    """A copy of the package in `site-packages`, the layout a wheel installs."""
    shutil.copytree(
        _REPO_ROOT / "orchestrator",
        site_packages / "orchestrator",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    return site_packages


def launch_installed(
    site_packages: Path,
    home: Path,
    arguments: Sequence[str],
    exported: Mapping[str, str],
) -> subprocess.CompletedProcess[str]:
    """Run a fresh interpreter over the copy in `site-packages`, from `home`.

    The process sees `home` as its home and working directory, a `PATH`, and
    nothing else the test runner's environment holds: only `exported` is
    added, so neither a checkout's `.env` nor an inherited setting answers for
    the case.
    """
    environment = {
        "PATH": os.environ.get("PATH", os.defpath),
        "HOME": str(home),
        "PYTHONPATH": str(site_packages),
        **exported,
    }
    return subprocess.run(
        (sys.executable, *arguments),
        cwd=home,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=_LAUNCH_TIMEOUT_SECONDS,
    )
