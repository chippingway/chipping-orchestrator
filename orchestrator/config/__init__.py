# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Configuration package: the public settings surface over resolved env values.
This initializer binds rather than resolves: the first import and each explicit
reload run the resolver its leaves own and bind each resolved setting here as
a module attribute, so callers read and tests patch it on this package.
`__all__` publishes those settings, the repository specs as the copy
`default_repo_specs` returns, beside `REPO_ROOT` and `RepoSpec`; no GitHub
token is ever loaded from a `.env`.
"""
from __future__ import annotations

import datetime
import os
import sys
from pathlib import Path
from typing import NoReturn
from zoneinfo import ZoneInfo

from orchestrator.config import credentials, environment
from orchestrator.config.models import RepoSpec as RepoSpec

# The private `_config_*` / `_parse_agent_spec` / `_resolve_github_token` names
# below are internal to `orchestrator`, and stay out of `__all__`.
__all__ = [
    "AGENT_GIT_EMAIL",
    "AGENT_GIT_NAME",
    "AGENT_TIMEOUT",
    "AGY_BIN",
    "ALLOWED_ISSUE_AUTHORS",
    "BASE_BRANCH",
    "CLAUDE_BIN",
    "CLOSED_ISSUE_SWEEP_EVERY_N_TICKS",
    "CODEX_BIN",
    "DECOMPOSE",
    "DECOMPOSE_AGENT",
    "DECOMPOSE_AGENT_ARGS",
    "DECOMPOSE_AGENT_SPEC",
    "DEPENDENCY_POLL_EVERY_N_TICKS",
    "DEV_AGENT",
    "DEV_AGENT_ARGS",
    "DEV_AGENT_SPEC",
    "DEV_SESSION_MAX_RESUMES",
    "EVENT_LOG_PATH",
    "EXPOSE_TRACKED_REPOS",
    "GITHUB_TOKENS",
    "HITL_HANDLE",
    "HITL_HANDLES",
    "HITL_MENTIONS",
    "IN_REVIEW_DEBOUNCE_SECONDS",
    "LOG_DIR",
    "MAX_ADDED_LINES",
    "MAX_AGENT_RUNS_PER_ISSUE",
    "MAX_CONFLICT_ROUNDS",
    "MAX_PARALLEL_ISSUES_GLOBAL",
    "MAX_PARALLEL_ISSUES_PER_REPO",
    "MAX_RETRIES_PER_DAY",
    "MAX_REVIEW_ROUNDS",
    "ORCHESTRATOR_BASE_BRANCH",
    "POLL_INTERVAL",
    "PR_REF_IN_SUBJECT",
    "REMOTE_NAME",
    "REPO",
    "REPO_ROOT",
    "REVIEW_AGENT",
    "REVIEW_AGENT_ARGS",
    "REVIEW_AGENT_SPEC",
    "REVIEW_TIMEOUT",
    "SHUTDOWN_GRACE_SECONDS",
    "SQUASH_ON_APPROVAL",
    "TARGET_REPO_ROOT",
    "TERMINAL_ARTIFACT_CLEANUP_INTERVAL_SECONDS",
    "TERMINAL_ARTIFACT_CLEANUP_TIMEZONE",
    "TERMINAL_ARTIFACT_CLEANUP_WINDOW",
    "VERIFY_COMMANDS",
    "VERIFY_TIMEOUT",
    "WORKFLOW_TRANSITION_GUARD",
    "WORKTREES_DIR",
    "RepoSpec",
    "default_repo_specs",
]

# Two levels above this package (`orchestrator/config/`): a source checkout's
# root, or the environment's `site-packages` for an installed package.
REPO_ROOT = Path(__file__).resolve().parents[2]


def _config_error(message: str) -> NoReturn:
    """Raise `SystemExit(message)`: uncaught, status 1 and `message` on stderr."""
    sys.exit(message)


def _config_warning(message: str) -> None:
    """Emit a non-fatal configuration diagnostic to stderr."""
    sys.stderr.write(f"{message}\n")


def _parse_agent_spec(name: str, spec: str) -> tuple[str, tuple[str, ...]]:
    """Parse a shell-like backend spec into (backend, extra_args).

    `environment.parse_agent_spec` bound to the error funnel above, so a caller
    re-parsing a spec gets the same abort a bad one gets at import.
    """
    return environment.parse_agent_spec(name, spec, _config_error)


# Bound here so a test can patch it on this package, as it patches a setting,
# for a caller that resolves a token through this name.
_resolve_github_token = credentials.resolve_github_token


# Built at import rather than cached on `environment`, so a reload of this
# module resolves against the current `os.environ`.
_RESOLVED = environment._SettingsResolver(
    os.environ, REPO_ROOT, _config_error, _config_warning,
).resolve()

# What a setting below that the environment supplies means, and its default, are
# in `docs/configuration.md`, which links the page the sink paths are on.
REPO: str = _RESOLVED["REPO"]

# The configured repositories' distinct tokens, held for the redactor's
# selection alone (`credentials.secret_values`): the GitHub client and the git
# transport resolve their own spec's token when they need it.
GITHUB_TOKENS: tuple[str, ...] = _RESOLVED["GITHUB_TOKENS"]
POLL_INTERVAL: int = _RESOLVED["POLL_INTERVAL"]
AGENT_TIMEOUT: int = _RESOLVED["AGENT_TIMEOUT"]

CLOSED_ISSUE_SWEEP_EVERY_N_TICKS: int = _RESOLVED["CLOSED_ISSUE_SWEEP_EVERY_N_TICKS"]

DEPENDENCY_POLL_EVERY_N_TICKS: int = _RESOLVED["DEPENDENCY_POLL_EVERY_N_TICKS"]

SHUTDOWN_GRACE_SECONDS: int = _RESOLVED["SHUTDOWN_GRACE_SECONDS"]

LOG_DIR: Path = _RESOLVED["LOG_DIR"]

EVENT_LOG_PATH = _RESOLVED["EVENT_LOG_PATH"]

REVIEW_TIMEOUT: int = _RESOLVED["REVIEW_TIMEOUT"]
MAX_REVIEW_ROUNDS: int = _RESOLVED["MAX_REVIEW_ROUNDS"]
MAX_CONFLICT_ROUNDS: int = _RESOLVED["MAX_CONFLICT_ROUNDS"]
MAX_RETRIES_PER_DAY: int = _RESOLVED["MAX_RETRIES_PER_DAY"]
MAX_AGENT_RUNS_PER_ISSUE: int = _RESOLVED["MAX_AGENT_RUNS_PER_ISSUE"]
DEV_SESSION_MAX_RESUMES: int = _RESOLVED["DEV_SESSION_MAX_RESUMES"]
HITL_HANDLES: tuple[str, ...] = _RESOLVED["HITL_HANDLES"]
HITL_HANDLE: str = _RESOLVED["HITL_HANDLE"]
HITL_MENTIONS: str = _RESOLVED["HITL_MENTIONS"]
# Blank resolves to `()`, which `runtime.startup.require_issue_authors` refuses.
ALLOWED_ISSUE_AUTHORS: tuple[str, ...] = _RESOLVED["ALLOWED_ISSUE_AUTHORS"]
CODEX_BIN: str = _RESOLVED["CODEX_BIN"]
CLAUDE_BIN: str = _RESOLVED["CLAUDE_BIN"]
AGY_BIN: str = _RESOLVED["AGY_BIN"]

# Each `*_SPEC` is the configured string verbatim, the form pinned state keeps.
DEV_AGENT_SPEC: str = _RESOLVED["DEV_AGENT_SPEC"]
DEV_AGENT: str = _RESOLVED["DEV_AGENT"]
DEV_AGENT_ARGS: tuple[str, ...] = _RESOLVED["DEV_AGENT_ARGS"]
REVIEW_AGENT_SPEC: str = _RESOLVED["REVIEW_AGENT_SPEC"]
REVIEW_AGENT: str = _RESOLVED["REVIEW_AGENT"]
REVIEW_AGENT_ARGS: tuple[str, ...] = _RESOLVED["REVIEW_AGENT_ARGS"]
DECOMPOSE_AGENT_SPEC: str = _RESOLVED["DECOMPOSE_AGENT_SPEC"]
DECOMPOSE_AGENT: str = _RESOLVED["DECOMPOSE_AGENT"]
DECOMPOSE_AGENT_ARGS: tuple[str, ...] = _RESOLVED["DECOMPOSE_AGENT_ARGS"]

AGENT_GIT_NAME: str = _RESOLVED["AGENT_GIT_NAME"]
AGENT_GIT_EMAIL: str = _RESOLVED["AGENT_GIT_EMAIL"]

TARGET_REPO_ROOT: Path = _RESOLVED["TARGET_REPO_ROOT"]

WORKTREES_DIR: Path = _RESOLVED["WORKTREES_DIR"]

BASE_BRANCH: str = _RESOLVED["BASE_BRANCH"]

REMOTE_NAME: str = _RESOLVED["REMOTE_NAME"]

MAX_PARALLEL_ISSUES_PER_REPO: int = _RESOLVED["MAX_PARALLEL_ISSUES_PER_REPO"]
MAX_PARALLEL_ISSUES_GLOBAL: int = _RESOLVED["MAX_PARALLEL_ISSUES_GLOBAL"]

WORKFLOW_TRANSITION_GUARD: str = _RESOLVED["WORKFLOW_TRANSITION_GUARD"]

_REPO_SPECS: list[RepoSpec] = _RESOLVED["REPO_SPECS"]


def default_repo_specs() -> list[RepoSpec]:
    """The RepoSpecs `repositories.build_repo_specs` selected at import.

    Returns a fresh list copy so callers cannot mutate the cached result.
    """
    return list(_REPO_SPECS)


ORCHESTRATOR_BASE_BRANCH: str = _RESOLVED["ORCHESTRATOR_BASE_BRANCH"]

IN_REVIEW_DEBOUNCE_SECONDS: int = _RESOLVED["IN_REVIEW_DEBOUNCE_SECONDS"]

DECOMPOSE: bool = _RESOLVED["DECOMPOSE"]

MAX_ADDED_LINES: int = _RESOLVED["MAX_ADDED_LINES"]

SQUASH_ON_APPROVAL: bool = _RESOLVED["SQUASH_ON_APPROVAL"]

PR_REF_IN_SUBJECT: bool = _RESOLVED["PR_REF_IN_SUBJECT"]

EXPOSE_TRACKED_REPOS: bool = _RESOLVED["EXPOSE_TRACKED_REPOS"]

TERMINAL_ARTIFACT_CLEANUP_INTERVAL_SECONDS: int = _RESOLVED[
    "TERMINAL_ARTIFACT_CLEANUP_INTERVAL_SECONDS"
]

TERMINAL_ARTIFACT_CLEANUP_WINDOW: tuple[datetime.time, datetime.time] | None = _RESOLVED[
    "TERMINAL_ARTIFACT_CLEANUP_WINDOW"
]
TERMINAL_ARTIFACT_CLEANUP_TIMEZONE: ZoneInfo | None = _RESOLVED[
    "TERMINAL_ARTIFACT_CLEANUP_TIMEZONE"
]

VERIFY_COMMANDS: tuple[str, ...] = _RESOLVED["VERIFY_COMMANDS"]
VERIFY_TIMEOUT: int = _RESOLVED["VERIFY_TIMEOUT"]
