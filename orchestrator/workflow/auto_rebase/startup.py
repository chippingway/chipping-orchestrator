# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Anchoring one auto-rebase, and the ways starting it can end badly.

The pre-rebase SHA is the lease a later force-push is pinned to and the anchor a
crashed tick is recovered from, so it has to be readable before git may move HEAD
and pinned before the rewrite runs -- an attempt that mutated the worktree
first and recorded the anchor second would leave a tick that died in between
with a rewritten branch nobody can compare against. What goes down in that write
beside it is in `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import logging

from github.PullRequest import PullRequest

from orchestrator import config
from orchestrator.git import commands
from orchestrator.git.base_sync import checkout_proof, pre_pr
from orchestrator.git.publication import probes as publication_probes
from orchestrator.git.verification import probes
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import attempts, conflicts, persistence
from orchestrator.workflow.auto_rebase.models import _AutoRebaseContext, _ConflictRouteContext
from orchestrator.workflow.auto_rebase.state import (
    _PENDING_PUSH_SHA,
    _PENDING_REWRITE_BASE,
    _PENDING_REWRITE_PR,
    _PENDING_REWRITE_STAGE,
    _REASON_AUTO_BASE_REBASE_FAILED,
)

log = logging.getLogger("orchestrator.base_sync")


def _park_unreadable_pre_rebase_head(context: _AutoRebaseContext) -> None:
    """Fail closed when the lease and recovery anchor cannot be read."""
    log.error(
        "issue=#%d cannot read local HEAD before auto base rebase; "
        "parking awaiting human (no rebase attempted)",
        context.issue.number,
    )
    spec = context.spec
    persistence._park_auto_rebase_failure(
        context.gh,
        context.issue,
        context.state,
        message=(
            f"{config.HITL_MENTIONS} PR #{context.pr_number} is "
            f"{context.behind} commit(s) behind "
            f"`{spec.remote_name}/{spec.base_branch}`, "
            "but the orchestrator could not read local `HEAD` on "
            "the per-issue worktree before attempting the auto "
            "rebase. Force-with-lease pushes and the crash-recovery "
            "anchor both require a known pre-rebase SHA, so the "
            "rebase was skipped. Inspect the worktree's git state "
            "and reply on this issue with anything to retry."
        ),
        reason=_REASON_AUTO_BASE_REBASE_FAILED,
    )


def _record_auto_rebase_attempt(
    context: _AutoRebaseContext,
    before_sha: str,
    consumed_comment_id: int | None,
) -> None:
    """Persist the anchor, the attempt's terms, the base tip, and any retry unpark.

    All of it before git runs, since what the attempt started from cannot be read
    back afterwards. The base tip is no exception (`_frozen_base`): that ref
    lives in a store the worktree can write, so read once git has returned it may
    name a commit the replay was never made onto.
    """
    if consumed_comment_id is not None:
        context.state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, consumed_comment_id)
        context.state.clear_park()
    context.state.set(_PENDING_PUSH_SHA, before_sha)
    context.state.set(_PENDING_REWRITE_PR, context.pr_number)
    context.state.set(_PENDING_REWRITE_STAGE, str(context.label))
    context.state.set(_PENDING_REWRITE_BASE, _frozen_base(context) or None)
    context.gh.write_pinned_state(context.issue, context.state)


def _frozen_base(context: _AutoRebaseContext) -> str:
    """The commit `<remote>/<base>` names in `context`'s checkout now, or "" where it reads as none.

    Resolved by the reading `git/base_sync/rewrite_facts` counts a replay against its base with
    (`publication.probes._branch_divergence`), so the tip frozen here and the
    one a landed head is counted against are spelled by one owner.
    """
    base = publication_probes._branch_divergence(context.spec, context.worktree, context.spec.base_branch)
    return base.tip if base.readable else ""


def _handle_failed_auto_rebase(
    context: _AutoRebaseContext,
    pr: PullRequest,
    conflicted_files: list[str],
) -> None:
    """Ask git to abort a failed rebase, then route conflicts or park other failures.

    An abort that fails is logged, and the attempt is dropped and the route or the
    park taken behind it all the same.

    Over a checkout no longer proven the issue's own, nothing is aborted, routed,
    or parked, and the anchor stands (`git/base_sync/checkout_proof`).
    """
    if not checkout_proof._still_its_checkout(
        context.spec, context.issue.number, context.worktree, "aborting the rebase",
    ):
        return
    abort = commands._git_hardened("rebase", "--abort", cwd=context.worktree)
    if abort.returncode != 0:
        log.warning(
            "issue=#%d base rebase failed and abort failed: %s",
            context.issue.number,
            (abort.stderr or "").strip(),
        )
    attempts._clears_the_attempt(context.state)
    if conflicted_files:
        conflicts._route_pr_worktree_to_resolving_conflict(_ConflictRouteContext(
            gh=context.gh,
            spec=context.spec,
            issue=context.issue,
            state=context.state,
            pr_number=context.pr_number,
            label=context.label,
            behind=context.behind,
            conflicted_files=conflicted_files,
            pr_head_sha=getattr(pr.head, "sha", None) or None,
        ))
        return

    log.warning(
        "issue=#%d base rebase failed without conflicted files; "
        "parking awaiting human (refresh-only recovery on a new "
        "issue comment)",
        context.issue.number,
    )
    spec = context.spec
    persistence._park_auto_rebase_failure(
        context.gh,
        context.issue,
        context.state,
        message=(
            f"{config.HITL_MENTIONS} PR #{context.pr_number} is "
            f"{context.behind} commit(s) behind "
            f"`{spec.remote_name}/{spec.base_branch}` "
            "and the auto rebase failed for a non-conflict reason "
            "(planted hook, smudge filter, permissions, ...). The "
            "worktree was restored to the pre-rebase SHA via "
            "`git rebase --abort`. Investigate the worktree / hooks, "
            "then reply on this issue with anything once the "
            "underlying problem is fixed; the next polling tick will "
            "re-attempt the auto rebase."
        ),
        reason=_REASON_AUTO_BASE_REBASE_FAILED,
    )


def _start_auto_rebase(
    context: _AutoRebaseContext,
    pr: PullRequest,
    consumed_comment_id: int | None,
) -> str | None:
    """Anchor and execute the rebase, returning the known pre-rebase SHA.

    None where no clean rebase came of it: an unreadable head and a failed rebase
    are parked or routed here, and a checkout no longer proven the issue's own is
    left as it stands. Refused ahead of the anchor's write, that checkout leaves
    nothing recorded, so a head read off a switched tree is no anchor; refused
    behind it, the anchor stands for the recovery that finds the checkout
    restored.
    """
    before_sha = probes._head_sha(context.worktree) or ""
    if not checkout_proof._still_its_checkout(
        context.spec, context.issue.number, context.worktree, "anchoring the rebase",
    ):
        return None
    if not before_sha:
        _park_unreadable_pre_rebase_head(context)
        return None
    _record_auto_rebase_attempt(context, before_sha, consumed_comment_id)
    if not checkout_proof._still_its_checkout(
        context.spec, context.issue.number, context.worktree, "rebasing the checkout",
    ):
        return None
    succeeded, conflicted_files = pre_pr._rebase_base_into_worktree(
        context.spec, context.worktree,
    )
    if not succeeded:
        _handle_failed_auto_rebase(context, pr, conflicted_files)
        return None
    if _frozen_base(context) != (context.state.get(_PENDING_REWRITE_BASE) or ""):
        # The readings on either side of the rebase disagree, one that read as
        # nothing included, so nothing says which tip the replay sits on; the
        # replay's own record carries the blank.
        context.state.set(_PENDING_REWRITE_BASE, None)
    return before_sha
