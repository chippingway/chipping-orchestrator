# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Non-secret ``.env`` parsing and loading.

Which one file is read, and why its token keys are refused, are in
``docs/configuration.md#where-env-is-read`` and
``docs/configuration.md#github-personal-access-token``.
"""
from __future__ import annotations

from collections.abc import Callable, MutableMapping
from pathlib import Path

from orchestrator.service import paths as _service_paths

_SECRET_KEYS = frozenset((
    "GITHUB_TOKEN",
    "GH_TOKEN",
    "GITHUB_PAT",
    "GH_ENTERPRISE_TOKEN",
    "GITHUB_ENTERPRISE_TOKEN",
    "GIT_TOKEN",
))
_TRUE_VALUES = frozenset(("1", "true", "on", "yes"))


def strip_dotenv_quotes(dotenv_value: str) -> str:
    """Strip one matched outer quote pair while preserving inner quotes."""
    stripped_value = dotenv_value.strip()
    if len(stripped_value) < 2:
        return stripped_value
    quote = stripped_value[0]
    if quote in ('"', "'") and stripped_value[-1] == quote:
        return stripped_value[1:-1]
    return stripped_value


def _load_entry(
    raw_line: str,
    env_path: Path,
    environ: MutableMapping[str, str],
    config_warning: Callable[[str], None],
) -> None:
    """Load one ``.env`` line, warning on and skipping secret keys."""
    line = raw_line.strip()
    if not line or line.startswith("#"):
        return
    raw_key, _sep, raw_value = line.partition("=")
    key = raw_key.strip()
    if key in _SECRET_KEYS:
        config_warning(
            f"orchestrator: ignoring {key} in {env_path}; the implementer "
            "agent can read this file. Move the token to "
            "~/.config/<owner>/<repo>/token (one per configured repository) "
            f"or export {key} before launching.",
        )
        return
    environ.setdefault(key, strip_dotenv_quotes(raw_value))


def dotenv_path(repo_root: Path) -> Path:
    """The one ``.env`` to read: a source checkout's own, else the user's."""
    if _service_paths.is_source_checkout(repo_root):
        return repo_root / ".env"
    return _service_paths.settings_file()


def load_dotenv(
    repo_root: Path,
    environ: MutableMapping[str, str],
    config_warning: Callable[[str], None],
) -> None:
    """Load safe entries from the selected ``.env`` into ``environ``."""
    if environ.get("ORCHESTRATOR_SKIP_DOTENV", "").strip().lower() in _TRUE_VALUES:
        return
    env_path = dotenv_path(repo_root)
    if not env_path.exists():
        return
    for raw_line in env_path.read_text().splitlines():
        _load_entry(raw_line, env_path, environ, config_warning)
