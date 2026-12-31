# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The road a reviewer-requested fix round's result comes down.

The disposition itself is the one every fix road shares (`fix_disposition`).

How such a round is recorded, published, and settled is in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import guards as _guards
from orchestrator.workflow.stages.validating import fix_disposition as _disposition, models as _models

_ROAD = _disposition.FixRoad(
    _guards._ROUTE_DEV_FIX,
    left="left committed work on the branch answering the reviewer's requested changes",
    earned_by="a review round",
    answers_a_request=True,
)


def _post_requested_fix_result(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    run: _models._DevFixRun,
) -> str:
    """Post-agent handling for a reviewer-requested fix round.

    ``"pushed"`` is a commit that passed the size gate and reached the pull request; ``"reported"`` a run that
    pushes nothing, whose report is recorded, over a head proved the pull request's and pending its binding;
    ``"parked"`` everything else, a held candidate and an interrupted run included. An interrupted run stages,
    posts, and publishes nothing.

    `run.handed` names the report contract; which run owes a report under it is
    `fix_disposition._owes_a_report_of_its_own`'s to say.
    """
    return _ROAD.disposes(gh, spec, issue, state, run)
