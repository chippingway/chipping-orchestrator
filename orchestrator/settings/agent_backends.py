# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The agent backend names, and the error a name outside them is refused with.

Each name is a persisted value as well as a setting: pinned state records the
backend a session was launched under, and analytics rows the backend a run was
metered as, so renaming one is a format change (C-03) rather than a refactor.
The configuration validates the first token of every ``*_AGENT`` spec against
them, the service validates a setup's answer against them, the agent runner
dispatches on them, and the usage parsers meter a run by them; each reads them
here, and the runner and the parsers refuse any other name with
``UnknownAgentBackendError``.

Nothing here imports from the package, so the service can read the names on a
host where importing the configuration would exit.
"""
from __future__ import annotations

CLAUDE = "claude"
CODEX = "codex"
AGY = "agy"

# In the order a choice of them is offered and a refusal lists them.
AGENT_BACKENDS = (CLAUDE, CODEX, AGY)

# How a refusal words that list: each name quoted, the last after an "or".
_LEADING = ", ".join(map(repr, AGENT_BACKENDS[:-1]))
_LAST = repr(AGENT_BACKENDS[-1])


class UnknownAgentBackendError(ValueError):
    """A backend name that is none of ``AGENT_BACKENDS``."""

    def __init__(self, backend: str) -> None:
        super().__init__(f"unknown agent backend {backend!r}; expected {_LEADING}, or {_LAST}")
