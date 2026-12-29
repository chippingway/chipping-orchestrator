# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Environment resolution for the config package.

This module owns env-value parsing and the `_SettingsResolver` that drives the
whole pipeline, from the `.env` load to the resolved settings mapping. The
abort-on-invalid and warn-to-stderr diagnostics are injected rather than read
off the package that binds the mapping. What each setting means is in
`docs/configuration.md`; a comment here gives a default's own reason.
"""
from __future__ import annotations

import datetime
import re
import shlex
from collections.abc import Callable, Mapping, MutableMapping
from pathlib import Path
from typing import Any, NoReturn
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from orchestrator.config import credentials, layout, models, repositories
from orchestrator.config._dotenv import _TRUE_VALUES, load_dotenv
from orchestrator.service import paths as _service_paths
from orchestrator.settings import agent_backends

ConfigError = Callable[[str], NoReturn]
ConfigWarning = Callable[[str], None]

# Default value for boolean env knobs that ship enabled.
_DEFAULT_ENABLED = "on"
_DEFAULT_REPO = "chippingway/chipping-orchestrator"
_DEFAULT_HITL = "geserdugarov"

# Deliberately generous: a bound on what one reviewer is asked to read in a
# sitting, not a target.
_DEFAULT_MAX_ADDED_LINES = 4000

# Agent runs one issue may spend over its whole life. Finite by default, so a
# runaway issue is bounded even when no per-stage budget catches it.
_DEFAULT_MAX_AGENT_RUNS_PER_ISSUE = 50

# A day, because what a pass reclaims is disk rather than anything the workflow
# waits on.
_DEFAULT_ARTIFACT_CLEANUP_INTERVAL_SECONDS = 86400

_DEFAULT_DEPENDENCY_POLL_EVERY_N_TICKS = 5

_CLEANUP_WINDOW_SETTING = "TERMINAL_ARTIFACT_CLEANUP_WINDOW"
_CLEANUP_TIMEZONE_SETTING = "TERMINAL_ARTIFACT_CLEANUP_TIMEZONE"

# One 24-hour `HH:MM` endpoint. The digit classes are spelled in ASCII because
# `\d` also admits other scripts' digits, which `datetime.time` would then be
# asked to read.
_CLOCK_ENDPOINT = "(?:[01][0-9]|2[0-3]):[0-5][0-9]"
_CLEANUP_WINDOW_PATTERN = re.compile(f"{_CLOCK_ENDPOINT}-{_CLOCK_ENDPOINT}")


def parse_agent_spec(
    setting_name: str,
    agent_spec: str,
    config_error: ConfigError,
) -> tuple[str, tuple[str, ...]]:
    """Parse a shell-like backend spec into (backend, extra_args).

    The backend comes back lowercased. An empty spec, one `shlex` cannot split,
    and a first token outside `AGENT_BACKENDS` each abort through
    `config_error`. The format is in `docs/configuration.md#agent-roles`.
    """
    raw_spec = (agent_spec or "").strip()
    if not raw_spec:
        config_error(
            f"orchestrator: {setting_name}={agent_spec!r} is empty; "
            "expected 'codex', 'claude', or 'agy' (optionally followed by CLI args)",
        )
    try:
        spec_tokens = shlex.split(raw_spec)
    except ValueError as error:
        config_error(
            f"orchestrator: {setting_name}={agent_spec!r} is not a valid "
            f"shell-like command spec ({error}); expected 'codex', 'claude', "
            "or 'agy' (optionally followed by CLI args)",
        )
    if not spec_tokens:
        config_error(
            f"orchestrator: {setting_name}={agent_spec!r} parses to no "
            "tokens; expected 'codex', 'claude', or 'agy' "
            "(optionally followed by CLI args)",
        )
    backend = spec_tokens[0].lower()
    if backend not in agent_backends.AGENT_BACKENDS:
        config_error(
            f"orchestrator: {setting_name}={agent_spec!r} first token "
            f"{spec_tokens[0]!r} is invalid; expected 'codex', 'claude', or 'agy'",
        )
    return backend, tuple(spec_tokens[1:])


class PositiveIntParser:
    """Callable positive-integer parser bound to the config error funnel."""

    def __init__(self, config_error: Callable[[str], NoReturn]) -> None:
        self._config_error = config_error

    def __call__(
        self,
        setting_name: str,
        raw_setting: str,
        default: int,
    ) -> int:
        stripped_setting = (raw_setting or "").strip()
        if not stripped_setting:
            return default
        try:
            parsed_setting = int(stripped_setting)
        except ValueError:
            self._config_error(
                f"orchestrator: {setting_name}={raw_setting!r} is not a "
                "valid integer; expected a positive integer (>= 1)",
            )
        if parsed_setting < 1:
            self._config_error(
                f"orchestrator: {setting_name}={raw_setting!r} must be >= 1 "
                "(zero or negative would block all work)",
            )
        return parsed_setting


class NonNegativeIntParser:
    """Callable non-negative-integer parser bound to the config error funnel.

    The shape a budget takes when zero is a value an operator means rather
    than a typo: `0` is that setting's own spelling of "unlimited", so only a
    negative -- a ceiling no run could ever come in under -- and a
    non-integer abort.
    """

    def __init__(self, config_error: Callable[[str], NoReturn]) -> None:
        self._config_error = config_error

    def __call__(
        self,
        setting_name: str,
        raw_setting: str,
        default: int,
    ) -> int:
        stripped_setting = (raw_setting or "").strip()
        if not stripped_setting:
            return default
        try:
            parsed_setting = int(stripped_setting)
        except ValueError:
            self._config_error(
                f"orchestrator: {setting_name}={raw_setting!r} is not a "
                "valid integer; expected 0 (unlimited) or a positive integer",
            )
        if parsed_setting < 0:
            self._config_error(
                f"orchestrator: {setting_name}={raw_setting!r} must be >= 0 "
                "(0 means unlimited; a negative ceiling refuses every run)",
            )
        return parsed_setting


class CleanupWindowParser:
    """Callable terminal-artifact cleanup window parser bound to the funnel.

    Reads the window and its timezone as one pair: a blank window resolves both
    to `None` and leaves the zone unread, and a set one resolves to its
    `(start, end)` clock times and the zone it demands. The spelling of both is
    in `docs/configuration.md#cadence-and-budgets`.
    """

    def __init__(self, config_error: ConfigError) -> None:
        self._config_error = config_error

    def __call__(self, environ: Mapping[str, str]) -> dict[str, Any]:
        window = self._window(environ.get(_CLEANUP_WINDOW_SETTING, ""))
        return {
            _CLEANUP_WINDOW_SETTING: window,
            _CLEANUP_TIMEZONE_SETTING: None if window is None else self._timezone(
                environ.get(_CLEANUP_TIMEZONE_SETTING, ""),
            ),
        }

    def _window(
        self, raw_window: str,
    ) -> tuple[datetime.time, datetime.time] | None:
        stripped_window = raw_window.strip()
        if not stripped_window:
            return None
        if _CLEANUP_WINDOW_PATTERN.fullmatch(stripped_window) is None:
            self._config_error(
                f"orchestrator: {_CLEANUP_WINDOW_SETTING}={raw_window!r} is not "
                "a valid window; expected 24-hour HH:MM-HH:MM such as "
                "03:00-05:00",
            )
        start, end = (
            datetime.time.fromisoformat(endpoint)
            for endpoint in stripped_window.split("-")
        )
        if start == end:
            self._config_error(
                f"orchestrator: {_CLEANUP_WINDOW_SETTING}={raw_window!r} starts "
                "where it ends; expected distinct HH:MM-HH:MM endpoints (an "
                "end earlier than the start crosses midnight)",
            )
        return start, end

    def _timezone(self, raw_timezone: str) -> ZoneInfo:
        stripped_timezone = raw_timezone.strip()
        if not stripped_timezone:
            self._config_error(
                f"orchestrator: {_CLEANUP_TIMEZONE_SETTING}={raw_timezone!r} is "
                f"empty but {_CLEANUP_WINDOW_SETTING} is set; expected an IANA "
                "timezone such as Asia/Novosibirsk",
            )
        try:
            zone = ZoneInfo(stripped_timezone)
        except (ZoneInfoNotFoundError, ValueError, OSError) as error:
            self._config_error(
                f"orchestrator: {_CLEANUP_TIMEZONE_SETTING}={raw_timezone!r} is "
                f"not a resolvable IANA timezone ({error}); expected a name such "
                "as Asia/Novosibirsk",
            )
        return zone


def parse_hitl_handles(raw_handles: str) -> tuple[str, ...]:
    """Normalize, deduplicate, and preserve configured handle order."""
    handles: list[str] = []
    seen_handles: set[str] = set()
    for raw_handle in raw_handles.split(","):
        hitl_handle = raw_handle.strip().lstrip("@").strip()
        if not hitl_handle or hitl_handle in seen_handles:
            continue
        handles.append(hitl_handle)
        seen_handles.add(hitl_handle)
    return tuple(handles)


def parse_verify_commands(raw_commands: str) -> tuple[str, ...]:
    """Split newline/semicolon commands, dropping blanks and comments."""
    commands: list[str] = []
    for raw_line in raw_commands.replace(";", "\n").splitlines():
        command = raw_line.strip()
        if command and not command.startswith("#"):
            commands.append(command)
    return tuple(commands)


class _SettingsResolver:
    """Resolve the settings `orchestrator.config` binds from one environment.

    The reads are split into small section methods so that each stays within
    the local-variable limit flake8 holds a function to.
    """

    def __init__(
        self,
        environ: MutableMapping[str, str],
        repo_root: Path,
        config_error: ConfigError,
        config_warning: ConfigWarning,
    ) -> None:
        self._environ = environ
        self._repo_root = repo_root
        self._config_error = config_error
        self._config_warning = config_warning

    def resolve(self) -> dict[str, Any]:
        """Load `.env` into the environment, then resolve the flat mapping."""
        load_dotenv(self._repo_root, self._environ, self._config_warning)
        resolved = self._identity()
        resolved.update(self._controls())
        resolved.update(self._agents())
        resolved.update(self._repos(resolved))
        return resolved

    def _identity(self) -> dict[str, Any]:
        env = self._environ
        repo = env.get("REPO", _DEFAULT_REPO)
        agent_timeout = int(env.get("AGENT_TIMEOUT", "1800"))
        event_log_raw = env.get("EVENT_LOG_PATH", "").strip()
        return {
            "REPO": repo,
            "POLL_INTERVAL": int(env.get("POLL_INTERVAL", "60")),
            "AGENT_TIMEOUT": agent_timeout,
            "REVIEW_TIMEOUT": int(env.get("REVIEW_TIMEOUT", str(agent_timeout))),
            "CLOSED_ISSUE_SWEEP_EVERY_N_TICKS": max(
                1, int(env.get("CLOSED_ISSUE_SWEEP_EVERY_N_TICKS", "1")),
            ),
            "SHUTDOWN_GRACE_SECONDS": max(
                1, int(env.get("SHUTDOWN_GRACE_SECONDS", "30")),
            ),
            "LOG_DIR": Path(env.get("LOG_DIR", str(self._repo_root / "logs"))),
            "EVENT_LOG_PATH": Path(event_log_raw) if event_log_raw else None,
        }

    def _controls(self) -> dict[str, Any]:
        env = self._environ
        positive_int = PositiveIntParser(self._config_error)
        non_negative_int = NonNegativeIntParser(self._config_error)
        # Default `warn` only logs an illegal transition, so the declared transition
        # table can be observed against live issues without blocking a write; flip to
        # `enforce` once the warn logs are clean.
        raw_guard = env.get("WORKFLOW_TRANSITION_GUARD", "")
        guard = raw_guard.strip().lower() or "warn"
        if guard not in ("off", "warn", "enforce"):
            self._config_error(
                f"orchestrator: WORKFLOW_TRANSITION_GUARD={raw_guard!r} is "
                "invalid; expected one of: off, warn, enforce",
            )
        return {
            "MAX_REVIEW_ROUNDS": int(env.get("MAX_REVIEW_ROUNDS", "3")),
            "MAX_CONFLICT_ROUNDS": int(env.get("MAX_CONFLICT_ROUNDS", "3")),
            "MAX_RETRIES_PER_DAY": int(env.get("MAX_RETRIES_PER_DAY", "3")),
            "DEV_SESSION_MAX_RESUMES": int(
                env.get("DEV_SESSION_MAX_RESUMES", "10"),
            ),
            "IN_REVIEW_DEBOUNCE_SECONDS": int(
                env.get("IN_REVIEW_DEBOUNCE_SECONDS", "600"),
            ),
            "VERIFY_TIMEOUT": int(env.get("VERIFY_TIMEOUT", "600")),
            "MAX_ADDED_LINES": positive_int(
                "MAX_ADDED_LINES",
                env.get("MAX_ADDED_LINES", ""),
                _DEFAULT_MAX_ADDED_LINES,
            ),
            "MAX_AGENT_RUNS_PER_ISSUE": non_negative_int(
                "MAX_AGENT_RUNS_PER_ISSUE",
                env.get("MAX_AGENT_RUNS_PER_ISSUE", ""),
                _DEFAULT_MAX_AGENT_RUNS_PER_ISSUE,
            ),
            "TERMINAL_ARTIFACT_CLEANUP_INTERVAL_SECONDS": positive_int(
                "TERMINAL_ARTIFACT_CLEANUP_INTERVAL_SECONDS",
                env.get("TERMINAL_ARTIFACT_CLEANUP_INTERVAL_SECONDS", ""),
                _DEFAULT_ARTIFACT_CLEANUP_INTERVAL_SECONDS,
            ),
            **CleanupWindowParser(self._config_error)(env),
            "DEPENDENCY_POLL_EVERY_N_TICKS": positive_int(
                "DEPENDENCY_POLL_EVERY_N_TICKS",
                env.get("DEPENDENCY_POLL_EVERY_N_TICKS", ""),
                _DEFAULT_DEPENDENCY_POLL_EVERY_N_TICKS,
            ),
            "VERIFY_COMMANDS": parse_verify_commands(env.get("VERIFY_COMMANDS", "")),
            "ORCHESTRATOR_BASE_BRANCH": env.get("ORCHESTRATOR_BASE_BRANCH", "main"),
            "WORKFLOW_TRANSITION_GUARD": guard,
            "DECOMPOSE": env.get(
                "DECOMPOSE", _DEFAULT_ENABLED,
            ).strip().lower() in _TRUE_VALUES,
            "SQUASH_ON_APPROVAL": env.get(
                "SQUASH_ON_APPROVAL", _DEFAULT_ENABLED,
            ).strip().lower() in _TRUE_VALUES,
            "PR_REF_IN_SUBJECT": env.get(
                "PR_REF_IN_SUBJECT", _DEFAULT_ENABLED,
            ).strip().lower() in _TRUE_VALUES,
            "EXPOSE_TRACKED_REPOS": env.get(
                "EXPOSE_TRACKED_REPOS", _DEFAULT_ENABLED,
            ).strip().lower() in _TRUE_VALUES,
        }

    def _agents(self) -> dict[str, Any]:
        env = self._environ
        handles = parse_hitl_handles(
            env.get("HITL_HANDLE", _DEFAULT_HITL),
        ) or (_DEFAULT_HITL,)
        resolved = self._one_agent("DEV_AGENT", agent_backends.CLAUDE)
        resolved.update(self._one_agent("REVIEW_AGENT", agent_backends.CODEX))
        resolved.update(self._one_agent("DECOMPOSE_AGENT", agent_backends.CLAUDE))
        resolved.update({
            "CODEX_BIN": env.get("CODEX_BIN", agent_backends.CODEX),
            "CLAUDE_BIN": env.get("CLAUDE_BIN", agent_backends.CLAUDE),
            "AGY_BIN": env.get("AGY_BIN", agent_backends.AGY),
            "AGENT_GIT_NAME": env.get("AGENT_GIT_NAME", "chipping-orchestrator"),
            # GitHub's noreply form, so the default address is nobody's mailbox.
            "AGENT_GIT_EMAIL": env.get(
                "AGENT_GIT_EMAIL", "chipping-orchestrator@users.noreply.github.com",
            ),
            "HITL_HANDLES": handles,
            "HITL_HANDLE": ",".join(handles),
            "HITL_MENTIONS": " ".join(
                f"@{hitl_handle}" for hitl_handle in handles
            ),
            "ALLOWED_ISSUE_AUTHORS": parse_hitl_handles(
                env.get("ALLOWED_ISSUE_AUTHORS", ""),
            ),
        })
        return resolved

    def _repos(self, resolved: dict[str, Any]) -> dict[str, Any]:
        env = self._environ
        positive_int = PositiveIntParser(self._config_error)
        default_spec = models.RepoSpec(
            slug=resolved["REPO"],
            target_root=Path(env.get("TARGET_REPO_ROOT", str(self._repo_root))),
            base_branch=env.get("BASE_BRANCH", "main"),
            remote_name=env.get("REMOTE_NAME", "origin"),
            parallel_limit=positive_int(
                "MAX_PARALLEL_ISSUES_PER_REPO",
                env.get("MAX_PARALLEL_ISSUES_PER_REPO", ""),
                1,
            ),
        )
        repos_raw = env.get("REPOS", "")
        specs = repositories.build_repo_specs(
            repos_raw,
            default_spec=(
                default_spec if _service_paths.is_source_checkout(self._repo_root) else None
            ),
            default_parallel_limit=default_spec.parallel_limit,
            config_error=self._config_error,
        )
        return {
            "TARGET_REPO_ROOT": default_spec.target_root,
            "BASE_BRANCH": default_spec.base_branch,
            "REMOTE_NAME": default_spec.remote_name,
            "MAX_PARALLEL_ISSUES_PER_REPO": default_spec.parallel_limit,
            "MAX_PARALLEL_ISSUES_GLOBAL": positive_int(
                "MAX_PARALLEL_ISSUES_GLOBAL",
                env.get("MAX_PARALLEL_ISSUES_GLOBAL", ""),
                3,
            ),
            "REPO_SPECS": specs,
            "WORKTREES_DIR": Path(env.get("WORKTREES_DIR", str(
                layout.default_worktrees_dir(
                    specs[0].target_root, from_repos=bool(repos_raw.strip()),
                ),
            ))),
            "GITHUB_TOKENS": credentials.resolve_github_tokens(
                spec.slug for spec in specs
            ),
        }

    def _one_agent(self, setting_name: str, default: str) -> dict[str, Any]:
        spec = self._environ.get(setting_name, default)
        backend, arguments = parse_agent_spec(setting_name, spec, self._config_error)
        return {
            f"{setting_name}_SPEC": spec,
            setting_name: backend,
            f"{setting_name}_ARGS": arguments,
        }
