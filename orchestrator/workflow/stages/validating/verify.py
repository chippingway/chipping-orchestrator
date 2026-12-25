# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The approval's local verify gate.

The approval gate runs `VERIFY_COMMANDS` under `VERIFY_TIMEOUT` over the
round's checkout (`_runs_the_gate`), ahead of the squash, and advances on
``"ok"`` and on the ``"not_run"`` an empty configuration returns. The
evidence the approval rests on is the verified evidence its proof was taken
over (`approved_evidence`); where its squash publishes another head, a passing
run of the gate on the approved head is what is carried onto it, as
orchestrator-executed evidence naming the commit it ran on, and the reviewer's
evidence where the run binds nothing -- an empty configuration's included
(`squash_evidence`).

What any other result says to the operator who has to fix it, and the reason
its park is filed under, are worded in the engine
(`workflow/engine/verify_failure_notices`), where the documenting stage's own
verification and a landed base rewrite's finish word a failed run the same
way. The park itself is the approval arc's to file (`approval`), through the
funnel every park of a reviewed subject takes (`review_parks`), since a
failure over a subject that moved while its notice was posted is no failure
of the approval, and a fresh reviewer answers it.
"""
from __future__ import annotations

from pathlib import Path

from orchestrator import config
from orchestrator.git.verification import models as _verify_models, runner as _verify_runner


def _runs_the_gate(worktree: Path) -> _verify_models.VerifyResult:
    """The approval's local run of the configured commands over `worktree`, under the configured timeout."""
    return _verify_runner._run_verify_commands(worktree, config.VERIFY_COMMANDS, config.VERIFY_TIMEOUT)
