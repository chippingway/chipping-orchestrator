# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from tests.support.fakes import seeded
from tests.workflow.fixtures import (
    LABEL_VALIDATING,
    _issue_branch,
    _open_pr_for,
    _PatchedWorkflowMixin,
)

ISSUE = 7
PR_NUMBER = 21
DEV_SESSION = "dev-sess"


class VerifyGateFixtureMixin(_PatchedWorkflowMixin):
    def _seeded(self, **state):
        defaults = {
            "pr_number": PR_NUMBER,
            "branch": _issue_branch(ISSUE),
            "dev_agent": "codex",
            "dev_session_id": DEV_SESSION,
            "review_round": 0,
        }
        defaults.update(state)
        world = seeded(ISSUE, label=LABEL_VALIDATING, **defaults)
        _open_pr_for(world.github, issue_number=ISSUE, pr_number=defaults["pr_number"])
        return world
