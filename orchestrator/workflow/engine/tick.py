# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One repo's polling pass: the order it drives, and how its issues execute.

`tick` is the whole per-repo unit of work, and the order of the passes it
drives is the contract. The base refresh goes first because everything after it
reads what that fetch left behind -- a handler would otherwise rebase onto the
base SHA its worktree was created at, and the skill catalog would ls-tree a
stale `<remote_name>/<base_branch>`. It is also the only pass whose failure is
caught here, because a fetch that fails must not cost the tick its issues; the
sweep and the catalog are internally fail-open and cannot raise at all.

The community sweep and the skill-catalog emission are driven from here rather
than from the stage tree because neither has a per-issue home: a PR the
orchestrator never opened carries no pinned state for a handler to consult, and
the catalog is producer-side observability about the repo rather than about any
issue. Both run before the scheduler / direct split so they fire exactly once
per tick on either path.

Past that split the tick either hands every issue to the scheduler and returns
without waiting, or, called directly with no scheduler, runs them itself one at
a time on the caller's thread. The scheduler is the one parallel mechanism: the
polling process always passes it, and it owns the per-repo cap
(`spec.parallel_limit`), the cross-repo cap, and the family mutex. The direct
driver reads none of those caps, so `parallel_limit` changes nothing there. It
streams `list_pollable_issues()` rather than materializing it, because
materializing it first would lose every already-yielded issue when a
pagination error raises mid-sweep, and it wraps each issue in its own
try/except, so one raising handler never stops the rest.

Every collaborator is named on the owner that defines it, the three passes
above included: `_refresh_base_and_worktrees` on `base_refresh.py` beside
this one, the sweep on `community.py`, and the catalog emission on
`orchestrator/skills/catalog.py`. A mock aimed at one of them lands on that
owner; one left anywhere else would let the real pass run. The line an
isolated per-issue failure reports on comes from `scheduled_dispatch.py` for
the same reason: the isolation points here and on the scheduler's family drain
would otherwise spell it more than one way.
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

    The direct-invocation driver: what a tick called without a scheduler runs,
    whatever `spec.parallel_limit` says. It streams directly over
    `gh.list_pollable_issues()` rather than materializing the list first.
    Materializing would change observable behavior on a partial enumeration
    failure (e.g. a PyGithub pagination error mid-sweep): this loop processes
    everything yielded BEFORE the failure, but a `list(...)` upfront would
    lose every already-yielded issue when the generator raises. Each dispatch
    is wrapped in its own try/except so one raising issue cannot stop the
    rest. An issue the enumeration yields is dispatched on the caller's own
    client; a held close it never reached is swept below through the cleanup
    worker pass, which mints a worker client for it.

    Handed to `_process_polled_issue` rather than straight to `_process_issue`,
    because the object this loop holds is the enumeration's own reading and no
    route may be taken on it: another poller on this host can advance the
    issue before this one holds its writer claim, and an owner reopened after
    this tick listed it has to be seen as reopened. The scheduler's submits
    get that from the refetch their worker hand-off already makes; this loop
    has no hand-off, so it takes the same classification and the same fresh
    read itself.

    Each issue goes with the moment read before the enumeration asks GitHub
    for its first page, which is no later than the read of any issue it
    yields -- a page this loop reaches an hour of agent runs later included.
    A pass under an issue's claim asks whether another poller held it after
    that moment, and a hold that ended before it is one the reading was taken
    after.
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

    A held observation is not a reading of this tick's: an earlier poll found
    the issue closed and could hand that to nobody. What the enumeration
    yields is decided by the labels the closed sweep queries, so a human who
    moves the label off one of them -- or closes the issue on a label the
    sweep does not query at all -- makes the owner unreachable, and the
    reading would be lost with it. So it is swept by number instead, on the
    strength of the observation alone, and the pass holds it exactly as every
    other cleanup does -- under the issue's writer claim, which a contender is
    refused with the observation still owed.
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
    The polling pass still refreshes base/worktrees and enumerates
    pollable issues, but each accepted per-issue callable is submitted to
    the scheduler and the tick returns without waiting for completion.
    The scheduler owns the cross-repo in-flight cap, the per-repo cap
    (`spec.parallel_limit` is threaded in as the per-call override), the
    "duplicate active issue" skip, and the family-aware mutex; it is the
    only way a tick's issues run concurrently, and `runtime.ticks.run_tick`
    always supplies it.

    None is the direct invocation: the tick runs the sequential driver,
    one issue at a time on the caller's thread, and gets no concurrency
    whatever `spec.parallel_limit` says.
    """
    try:
        # Threading the scheduler in here is what keeps an "active
        # issue" actually inert across the whole tick. The dispatch
        # path skips a duplicate submit at `scheduler.submit`, but the
        # base refresh would otherwise rebase the pre-PR worktree
        # under a still-running agent or relabel/state-mutate a
        # PR-having worktree while its handler is mid-write. The
        # refresh helper consults `scheduler.is_active` per worktree
        # so an in-flight issue's worktree and pinned state are left
        # alone until the worker exits; the issue's writer claim, which
        # it takes behind that, does the same against every other
        # poller on the host.
        _base_refresh._refresh_base_and_worktrees(gh, spec, scheduler=scheduler)
    except Exception:
        log.exception(
            "repo=%s pre-tick base refresh failed; continuing", spec.slug,
        )
    # Per-tick: label any open PR from an outsider author and ping HITL once.
    # Independent from the per-issue dispatch (PRs not driven by the
    # orchestrator have no pinned state to consult), so failures inside the
    # sweep are swallowed by its owner and cannot stop the tick.
    _community._sweep_community_contribution_prs(gh, spec)
    # Per-tick: snapshot the target repo's skill catalog into analytics.
    # Runs after the base refresh above has fetched
    # `<remote_name>/<base_branch>` so the ls-tree reads the current base
    # ref. Producer-side observability only and internally fail-open, so a
    # missing clone / git error never stops the tick; placed before the
    # scheduler / direct split so it fires once per tick on both paths.
    _catalog._emit_repo_skill_catalog(spec)
    if scheduler is not None:
        _dispatch._dispatch_via_scheduler(gh, spec, scheduler)
        return
    _run_sequential_tick(gh, spec)
