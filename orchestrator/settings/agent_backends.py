# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The agent backend names, and the error a name outside them is refused with.

Each name is a persisted value as well as a setting: pinned state records the
backend a session was launched under, and analytics rows the backend a run was
metered as, so renaming one is a format change rather than a refactor
(``docs/contracts.md#c-03-persisted-and-externally-consumed-formats``).
"""
from __future__ import annotations

CLAUDE = "claude"
CODEX = "codex"
AGY = "agy"

# In the order a setup offers them and ``UnknownAgentBackendError`` lists them.
AGENT_BACKENDS = (CLAUDE, CODEX, AGY)

# How that error words the list: each name quoted, the last after an "or".
_LEADING = ", ".join(map(repr, AGENT_BACKENDS[:-1]))
_LAST = repr(AGENT_BACKENDS[-1])


class UnknownAgentBackendError(ValueError):
    """A backend name that is none of ``AGENT_BACKENDS``."""

    def __init__(self, backend: str) -> None:
        super().__init__(f"unknown agent backend {backend!r}; expected {_LEADING}, or {_LAST}")
