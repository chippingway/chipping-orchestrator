# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One `resolving_conflict` tick, in the order its questions have to be asked.

The pinned `pr_number` is read first because everything below it needs the PR, and
the terminal arcs come next and outrank the rebase entirely. Everything past them
belongs to the rebase road (`routing`), a body edit's resume included. The tick is
specified in
`docs/state-machine.md#_handle_resolving_conflict-label-workflowresolving_conflict`.
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import record_admission as _record_admission, terminals as _terminals
from orchestrator.workflow.stages.conflicts import (
    models as _models,
    parks as _conflict_parks,
    routing as _routing,
)
from orchestrator.workflow.state import WorkflowLabel


def _handle_resolving_conflict(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue
) -> None:
    """Drive an unmergeable PR back to mergeable, or end the issue where the PR or the issue already ended."""
    state = _record_admission.admitted_state(gh, issue)
    ctx = _models._ConflictContext(gh, spec, issue, state)
    pr_number = state.get(_pinned_keys.PR_NUMBER)

    if pr_number is None:
        _park_conflict_missing_pr_number(ctx)
        return

    pr = gh.get_pr(int(pr_number))

    if _terminals._drain_review_pr_terminals(
        gh, spec, issue, state, pr, stage="resolving_conflict",
    ):
        return

    _routing._drive_conflict_rebase(ctx, pr, pr_number)


def _park_conflict_missing_pr_number(ctx: _models._ConflictContext) -> None:
    """Park a `resolving_conflict` issue that carries no pinned `pr_number`.

    A manual relabel from outside the normal route is the suspected cause; the
    rebase / push paths all need the PR. An already-parked issue is left alone
    so the park comment is not re-posted every tick.
    """
    if ctx.state.get(_pinned_keys.AWAITING_HUMAN):
        return
    _conflict_parks._park_conflict(
        ctx,
        # The label verbatim, since that is what a human types into GitHub.
        f"{config.HITL_MENTIONS} `{WorkflowLabel.RESOLVING_CONFLICT}` "
        "without a pinned "
        "`pr_number`; manual relabeling suspected. Set the workflow "
        f"label back to `{WorkflowLabel.VALIDATING}` after fixing.",
        reason="missing_pr_number",
    )
