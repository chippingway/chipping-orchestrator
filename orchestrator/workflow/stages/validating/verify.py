# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The approval's local verify gate.

What a run records, and which results advance the approval, are in
`docs/configuration.md#local-verification-gate`.
"""
from __future__ import annotations

from pathlib import Path

from orchestrator import config
from orchestrator.git.verification import models as _verify_models, runner as _verify_runner


def _runs_the_gate(worktree: Path) -> _verify_models.VerifyResult:
    """The approval's local run of the configured commands over `worktree`, under the configured timeout."""
    return _verify_runner._run_verify_commands(worktree, config.VERIFY_COMMANDS, config.VERIFY_TIMEOUT)
