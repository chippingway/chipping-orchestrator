# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether a run that moved no head is answering a report this issue owes.

When a run that moved no head publishes, and when it is read as a question, is in
`docs/workflow.md#developer-report-contract-in-developer-prompts`.
"""
from __future__ import annotations

from pathlib import Path

from orchestrator.agents.models import AgentResult
from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.github import pinned_state as _pinned_state
from orchestrator.workflow.engine import (
    report_delivery as _delivery,
    report_outcome_models as _outcome_models,
    report_outcomes as _outcomes,
)


def redelivers_an_owed_report(
    spec: _config_models.RepoSpec,
    state: _pinned_state.PinnedState,
    agent_result: AgentResult,
    worktree: Path,
    unread: bool | None = False,
) -> bool | None:
    """Whether this run answers a report this issue owes rather than a question.

    True only where the issue owes a report and the run ended on a report
    outcome. Where the branch's commits could be counted, one has to be ahead of
    base too: published without that, an empty branch would open a pull request
    with no diff in it. The debt is asked first, so an issue owing nothing pays
    for neither reading behind it.

    A count of that branch which did not return answers `unread`
    (`git/worktrees/creation._has_new_commits`).
    """
    if not _delivery.owes_a_report(state):
        return False
    if isinstance(
        _outcomes._report_outcome_of_run(agent_result),
        _outcome_models._ReportRefusal,
    ):
        return False
    return _worktree_creation._has_new_commits(spec, worktree, unread=unread)
