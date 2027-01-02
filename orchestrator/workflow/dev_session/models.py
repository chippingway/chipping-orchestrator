# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The plan one developer resume runs on, frozen before its first attempt."""
from __future__ import annotations

from dataclasses import dataclass

from orchestrator.workflow.engine.locked_session import LockedSession


@dataclass(frozen=True)
class _DevResumePlan:
    """The locked session -- spec, backend, args, and session id -- with the fresh-spawn decision beside it.

    Frozen together, so a resume cannot half-rotate a session.
    """

    session: LockedSession
    fresh_spawn: bool
    resume_count: int
