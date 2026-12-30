# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One repo's polling pass: the order it drives, and how its issues execute.

The order `tick` drives its passes in is the contract, and why each stands where
it does is in `docs/architecture.md#per-tick-flow-workflowengineticktick`. The
base refresh is the only pass whose failure is caught here, so that one that
raises does not cost the tick its issues; the sweep and the catalog log their
own.
"""
from __future__ import annotations

import logging

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.scheduler import claim_notes as _claim_notes
from orchestrator.scheduler.service import IssueScheduler
from orchestrator.skills import catalog as _catalog
from orchestrator.workflow.engine import (
    base_refresh as _base_refresh,
    community as _community,
    dispatch as _dispatch,
    dispatch_workers as _dispatch_workers,
    observations as _observations,
    scheduled_dispatch as _scheduled_dispatch,
)

log = logging.getLogger("orchestrator.workflow")


def _run_sequential_tick(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
) -> None:
    """Process this tick's pollable issues one at a time on the caller thread.

    It streams directly over `gh.list_pollable_issues()` rather than
    materializing the list first. Materializing would change observable
    behavior on a partial enumeration failure (e.g. a PyGithub pagination error
    mid-sweep): this loop processes everything yielded BEFORE the failure, but
    a `list(...)` upfront would lose every already-yielded issue when the
    generator raises. Each dispatch is wrapped in its own try/except so one
    raising issue cannot stop the rest. An issue the enumeration yields is
    dispatched on the caller's own client; a held close a completed enumeration
    never reached is swept below through the cleanup worker pass, which mints a
    worker client for it.

    Each issue goes with the moment read before the enumeration asks GitHub
    for its first page, which is no later than the read of any issue it
    yields.
    """
    yielded: set[int] = set()
    read_at = _claim_notes.moment()
    for issue in gh.list_pollable_issues():
        yielded.add(int(issue.number))
        try:
            _dispatch._process_polled_issue(gh, spec, issue, read_at=read_at)
        except Exception:
            log.exception(
                _scheduled_dispatch._PROCESSING_FAILED_LOG,
                spec.slug, issue.number,
            )
    _swept_unyielded(gh, spec, yielded)


def _swept_unyielded(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    yielded: set[int],
) -> None:
    """Sweep the held close observations this enumeration never reached.

    A human who moves the label off one the closed sweep queries leaves the
    enumeration nothing to yield, and nothing would act on the reading. So it
    is swept by number, through the cleanup pass a worker runs.
    """
    for owed in sorted(
        _observations.observed_closes(spec.slug) - yielded,
    ):
        try:
            _dispatch_workers._swept_for_cleanup(gh, spec, owed)
        except Exception:
            log.exception(
                _scheduled_dispatch._PROCESSING_FAILED_LOG, spec.slug, owed,
            )


def tick(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    *,
    scheduler: IssueScheduler | None = None,
) -> None:
    """Drive a single tick for one repo.

    `scheduler`, when supplied, takes over per-issue dispatch entirely.
    Each callable is submitted to it and the tick returns without waiting for
    completion.

    None is the direct invocation: the tick runs the sequential driver,
    one issue at a time on the caller's thread, and gets no concurrency
    whatever `spec.parallel_limit` says.
    """
    try:
        # The refresh skips an issue this scheduler reports active, so it
        # rebases no worktree, and moves no state or label, under a running
        # handler.
        _base_refresh._refresh_base_and_worktrees(gh, spec, scheduler=scheduler)
    except Exception:
        log.exception(
            "repo=%s pre-tick base refresh failed; continuing", spec.slug,
        )
    _community._sweep_community_contribution_prs(gh, spec)
    _catalog._emit_repo_skill_catalog(spec)
    if scheduler is not None:
        _dispatch._dispatch_via_scheduler(gh, spec, scheduler)
        return
    _run_sequential_tick(gh, spec)
