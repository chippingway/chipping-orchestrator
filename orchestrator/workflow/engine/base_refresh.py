# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The per-tick base refresh: which worktrees sync, and by which route.

The tick enters here because which issue's worktree may be touched, under
whose claim, and by which route are the workflow's decisions; the git layer
under it supplies the fetch, the checkout reads, and the rebase. The routes,
and what each question ahead of them protects, are in
`docs/state-machine.md#base-refresh` ("Base refresh").

Its lines report on `orchestrator.base_sync`, the channel the `auto_rebase` and
git `base_sync` owners a route runs through share. The one exception is a record
admission refuses, said on the `record_admission` owner's line, so that refusal
reads the same whether dispatch or this refresh met it.
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import branch_transport as _branch_transport, commands as _commands
from orchestrator.git.base_sync import checkout_proof as _checkout_proof, pre_pr as _pre_pr
from orchestrator.git.worktrees import (
    evidence as _evidence,
    models as _worktree_models,
    naming as _naming,
    paths as _paths,
)
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.scheduler import service as _scheduler_service, writer_claims as _writer_claims
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import (
    models as _base_sync_models,
    refresh_selection as _selection,
    state as _base_sync_state,
)
from orchestrator.workflow.engine import base_rewrite as _base_rewrite, record_admission as _record_admission

log = logging.getLogger("orchestrator.base_sync")

# What the refresh does over a record or a checkout it refuses.
_REFRESH_REFUSED = (
    "running no base refresh route over it and leaving its checkout, branches, and pull request as they stand"
)


def _worktree_behind_base(
    spec: _config_models.RepoSpec, worktree: Path, issue_number: int,
) -> int | None:
    """Return the base lag, or None when the comparison cannot be read."""
    base_ref = f"{spec.remote_name}/{spec.base_branch}"
    behind_result = _commands._git_hardened(
        "rev-list", "--count", f"HEAD..{base_ref}", cwd=worktree,
    )
    if behind_result.returncode != 0:
        log.debug(
            "issue=#%d skipping base sync: rev-list failed: %s",
            issue_number,
            (behind_result.stderr or "").strip(),
        )
        return None
    try:
        return int((behind_result.stdout or "0").strip() or "0")
    except ValueError:
        return None


def _sync_worktree_with_base(
    gh: _client.GitHubClient, spec: _config_models.RepoSpec, worktree: Path, issue_number: int,
) -> None:
    """Bring one per-issue worktree up to date with the configured base, as the issue's one writer.

    The issue's writer claim is taken first, ahead of the issue read, and held
    until the route the sync selects has ended. Nothing under it asks for the
    claim again, since a second writer would be refused by this hold. A refused
    claim skips this issue alone, with nothing of it read or written.
    """
    with _writer_claims.issue_writer(
        gh.repo_id, issue_number, repo_name=spec.slug,
    ) as held:
        if not held:
            log.debug(
                "issue=#%d skipping base sync: its writer claim was refused",
                issue_number,
            )
            return
        _sync_claimed_worktree(gh, spec, worktree, issue_number)


def _admitted_state(gh: _client.GitHubClient, issue) -> _pinned_state.PinnedState | None:
    """The pinned comment a route may be chosen on, read under the caller's claim, or None where no route may be.

    Nothing is asked of the comment before admission is
    (`record_admission.refuses`), and a refused one is logged and answers None.

    An operator's hard-skip is asked ahead of the comment, so a held issue's
    comment goes unread and says no refusal, whatever it carries -- and an issue
    that would not read at all (None) has no comment to admit.
    """
    if issue is None or _selection._hard_skipped(issue, issue.number):
        return None
    state = gh.read_pinned_state(issue)
    if _record_admission.refuses(state, _REFRESH_REFUSED):
        return None
    return state


def _stands_on_its_branch(
    spec: _config_models.RepoSpec, worktree: Path, issue_number: int, state: _pinned_state.PinnedState,
) -> bool:
    """Whether the record and the checkout both put this route on the issue's current branch.

    A record naming no branch live work may use (`naming._admitted_branch`) is
    refused with nothing derived in its place, and so is a checkout not proven
    this issue's own on that branch. Beside a pinned anchor the checkout may also
    be a detached HEAD whose unfinished rebase is rewriting exactly the
    issue's branch, which is how an interrupted attempt leaves its own
    checkout. Either refusal is logged and leaves everything as it stands.
    """
    if _naming._admitted_branch(state, spec, issue_number) is None:
        log.warning(
            "issue=#%d records no branch live work may use (branch %r, pull request %r); %s",
            issue_number, state.get(_pinned_keys.BRANCH), state.get(_pinned_keys.PR_NUMBER), _REFRESH_REFUSED,
        )
        return False
    identity = _evidence._checkout_identity(
        spec, issue_number, worktree, rebasing=bool(state.get(_base_sync_state._PENDING_PUSH_SHA)),
    )
    if identity is _worktree_models.ProbeAnswer.CONFIRMED:
        return True
    log.warning(
        "issue=#%d checkout %s is not proven this issue's own (%s); %s",
        issue_number, worktree, identity, _REFRESH_REFUSED,
    )
    return False


def _sync_claimed_worktree(
    gh: _client.GitHubClient, spec: _config_models.RepoSpec, worktree: Path, issue_number: int,
) -> None:
    """Route one worktree whose issue's writer claim this refresh holds.

    A PR worktree whose lag was counted reaches the coordinator so a pinned
    crash-recovery anchor is honored even when local HEAD already contains the
    latest base; a pre-PR one is rebased only when behind and not read as dirty,
    so a crash-recovered tree git names uncommitted edits in is left as it stands.

    A lag that cannot be counted at all ends the sync, with one exception: a
    pinned anchor over a pull request, which is answered on the coordinator's own
    gates instead (`auto_rebase/recovery_holds._answers_an_unreadable_checkout` says
    why).
    """
    issue = _selection._base_sync_issue(gh, issue_number)
    state = _admitted_state(gh, issue)
    if state is None or _selection._issue_skips_base_sync(
        issue, issue_number, state, worktree,
    ) or not _stands_on_its_branch(spec, worktree, issue_number, state):
        return

    pr_number = state.get(_pinned_keys.PR_NUMBER)
    if pr_number is None and _pre_pr._holds_uncommitted_work(worktree, issue_number):
        return

    behind = _worktree_behind_base(spec, worktree, issue_number)
    route = _base_rewrite._sync_unreadable_pr_worktree if behind is None else _base_rewrite._sync_pr_worktree_to_base
    if pr_number is not None and (behind is not None or state.get(_base_sync_state._PENDING_PUSH_SHA)):
        route(_base_sync_models._AutoRebaseContext(
            gh=gh,
            spec=spec,
            issue=issue,
            state=state,
            worktree=worktree,
            pr_number=int(pr_number),
            label=gh.workflow_label(issue),
            pending_pre_rebase_sha=str(state.get(_base_sync_state._PENDING_PUSH_SHA) or ""),
            recovering=False,
            # A lag nobody could count is none to route on.
            behind=behind or 0,
        ))
        return
    if behind and _checkout_proof._still_its_checkout(spec, issue_number, worktree, "rebasing the checkout"):
        _pre_pr._sync_pre_pr_worktree(
            spec, worktree, issue_number, behind,
            ahead_of_the_abort=_checkout_proof._asked_before(spec, issue_number, worktree, "aborting the rebase"),
        )


def _sync_discovered_worktree(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    worktree: Path,
    issue_number: int,
    scheduler: _scheduler_service.IssueScheduler | None,
) -> None:
    """Sync one discovered worktree unless its handler is still active.

    The scheduler is asked ahead of the writer claim, since an issue its
    worker is still running is one this process already knows to leave alone,
    with no lock to take for it. A sync that raises is logged and swallowed, so
    the walk goes on to the next worktree.
    """
    if scheduler is not None and scheduler.is_active(
        spec.slug, issue_number,
    ):
        log.debug(
            "repo=%s issue=#%d active in scheduler; skipping base "
            "sync until the worker completes", spec.slug, issue_number,
        )
        return
    try:
        _sync_worktree_with_base(gh, spec, worktree, issue_number)
    except Exception:
        log.exception(
            "repo=%s issue=#%d base sync failed; continuing",
            spec.slug, issue_number,
        )


def _refresh_base_and_worktrees(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    *,
    scheduler: _scheduler_service.IssueScheduler | None = None,
) -> None:
    """Fetch the spec's base branch once, then sync the per-issue worktrees
    standing under its root, one after another.

    A fetch that fails is logged and syncs nothing this tick. Behind one that
    landed, one issue's failure stops no other: keeping every issue moving
    matters more than perfect base sync.

    `scheduler`, when supplied, is consulted before each per-issue
    worktree sync: an issue whose handler is currently in flight in
    that scheduler is skipped this tick. `None` is a direct invocation: no scheduler worker runs
    beside it, so no worktree is skipped for one.
    """
    fetch_r = _branch_transport._authed_target_fetch(spec, spec.base_branch)
    if fetch_r.returncode != 0:
        log.warning(
            "repo=%s base fetch of %s/%s failed: %s",
            spec.slug, spec.remote_name, spec.base_branch,
            (fetch_r.stderr or "").strip(),
        )
        return

    root = _paths._repo_worktrees_root(spec)
    if not root.exists():
        return

    for worktree in sorted(root.iterdir()):
        issue_number = _selection._issue_worktree_number(worktree)
        if issue_number is not None:
            _sync_discovered_worktree(
                gh, spec, worktree, issue_number, scheduler,
            )
