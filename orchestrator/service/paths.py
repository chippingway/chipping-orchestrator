# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Where the running package sits, and where an installed one keeps its setup.

What makes a package root a source checkout, and which ``.env`` each layout
reads, is in `docs/configuration.md#where-env-is-read`. The installed paths are
read off the home directory at call time, so a caller that runs with
another ``HOME`` gets that home's paths.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

from orchestrator.service.checkouts import checkout_problem

# `orchestrator/service/` is two levels beneath the root the package sits in.
PACKAGE_ROOT = Path(__file__).resolve().parents[2]

_PROJECT_NAME = "chipping-orchestrator"

# Relative to the home directory, beside the `~/.config/<owner>/<repo>/token`
# files rather than inside any checkout or environment the package runs from.
_SETTINGS_DIR = Path(".config", _PROJECT_NAME)
_LOG_DIR = Path(".local", "state", _PROJECT_NAME, "logs")


def _names_this_project(root: Path) -> bool:
    """Whether ``root/pyproject.toml`` declares this distribution."""
    try:
        manifest = tomllib.loads(
            (root / "pyproject.toml").read_text(encoding="utf-8"),
        )
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return False
    project = manifest.get("project")
    return isinstance(project, dict) and project.get("name") == _PROJECT_NAME


def is_source_checkout(package_root: Path) -> bool:
    """Whether the package runs from this project's own source checkout."""
    # The manifest is read first: an installed root has none, and is then
    # answered without starting git.
    return (
        _names_this_project(package_root)
        and checkout_problem(package_root) is None
    )


def settings_dir() -> Path:
    """The directory an installed package's ``.env`` sits in."""
    return Path.home() / _SETTINGS_DIR


def settings_file() -> Path:
    """The ``.env`` an installed package loads its settings from."""
    return settings_dir() / ".env"


def log_dir() -> Path:
    """The log directory a setup gives an installed package."""
    return Path.home() / _LOG_DIR


def source_checkout_refusal(command: str, package_root: Path = PACKAGE_ROOT) -> str | None:
    """Why ``command`` refuses to run from ``package_root``, or ``None``.

    Only a source checkout is refused: it reads its own ``.env``, not the
    installed one ``command`` writes or checks.
    """
    if not is_source_checkout(package_root):
        return None
    installed = settings_file()
    own = package_root / ".env"
    guide = package_root / "docs" / "development.md"
    wrapper = package_root / "run.sh"
    return (
        f"chipping-orchestrator {command} is for an installed package, but this "
        f"one runs from the source checkout at {package_root}, which reads {own} "
        f"rather than {installed}; set the checkout up as {guide} describes and "
        f"launch it with {wrapper}"
    )
