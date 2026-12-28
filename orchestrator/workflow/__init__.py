# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The workflow package API: one polling tick, the labels, and the guard. It
publishes what `__all__` names: the per-repo `tick` it defines, and,
re-exported from their defining owners, the two label vocabularies
(`WorkflowLabel`, `ControlLabel`), the transition guard (`guard_transition`),
the predicate under it (`is_allowed_transition`), and the exception the guard
raises on an illegal write in enforce mode (`IllegalTransition`). `tick`
imports its driver inside the call, so the GitHub and git layers can import the
labels and guards without an initialization cycle; everything past this surface
is reached by importing the owner that defines it.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from orchestrator.workflow.state import (
    ControlLabel,
    WorkflowLabel,
)
from orchestrator.workflow.transition_guard import (
    IllegalTransition,
    guard_transition,
    is_allowed_transition,
)

if TYPE_CHECKING:
    from orchestrator import config
    from orchestrator.github.client import GitHubClient
    from orchestrator.scheduler import IssueScheduler

__all__ = (
    "ControlLabel",
    "IllegalTransition",
    "WorkflowLabel",
    "guard_transition",
    "is_allowed_transition",
    "tick",
)


def tick(
    gh: GitHubClient,
    spec: config.RepoSpec,
    *,
    scheduler: IssueScheduler | None = None,
) -> None:
    """Drive a single polling tick for one repo.

    The pass order, the scheduler / direct split, and the sequential driver
    a call without a scheduler runs -- per-issue isolation included -- are
    `workflow/engine/tick.py`. Only the scheduler runs a tick's issues
    concurrently; a direct call gets none, whatever `spec.parallel_limit`
    says. A test that has to intercept any of them patches the owner it is
    defined on.
    """
    from orchestrator.workflow.engine import tick as _engine_tick

    _engine_tick.tick(gh, spec, scheduler=scheduler)
