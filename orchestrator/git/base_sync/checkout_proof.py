# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The checkout an auto-rebase road is about to rewrite, proven the issue's own again.

Asked last ahead of a step that takes whatever the tree holds, since the tree
can be switched during any fetch, read, or write the road makes before it. Which
steps ask it, and what a refusal leaves standing, are in
`docs/state-machine.md#base-refresh` ("Base refresh").
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import evidence as _evidence
from orchestrator.git.worktrees.models import ProbeAnswer

log = logging.getLogger("orchestrator.base_sync")


def _still_its_checkout(
    spec: _config_models.RepoSpec, issue_number: int, worktree: Path, step: str,
) -> bool:
    """Whether `worktree` is still proven the issue's own ahead of `step`; said where it is not.

    Asked as a recovery asks it (`rebasing`), so the checkout an interrupted
    rebase of the issue's own branch leaves detached still answers, and the
    reset that puts it back on the anchor still runs.
    """
    identity = _evidence._checkout_identity(spec, issue_number, worktree, rebasing=True)
    if identity is ProbeAnswer.CONFIRMED:
        return True
    log.warning(
        "issue=#%d auto-rebase road: holding rather than %s, since %s is not proven this issue's own (%s); "
        "it is left for manual disposition with nothing more rebased, reset, cleaned, or parked",
        issue_number, step, worktree, identity,
    )
    return False


def _asked_before(
    spec: _config_models.RepoSpec, issue_number: int, worktree: Path, step: str,
) -> Callable[[], bool]:
    """`_still_its_checkout` bound to one checkout and one step, for an owner that asks it later."""
    return partial(_still_its_checkout, spec, issue_number, worktree, step)
