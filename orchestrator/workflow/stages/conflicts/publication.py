# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a clean rebase publishes, and the dev run a conflicted one starts.

A clean rebase publishes, or flips with nothing to publish, only over a proved clean
tree and a head that was read. Why a no-op is counted, and what the round's push
owes, is in
`docs/state-machine.md#_handle_resolving_conflict-label-workflowresolving_conflict`.
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import prompts as _prompts
from orchestrator.workflow.stages.conflicts import (
    evidence as _evidence,
    models as _models,
    outcomes as _outcomes,
    parks as _conflict_parks,
    replay_records as _replay_records,
    resume as _resume,
    state as _state,
    transitions as _transitions,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_push as _late_push,
    late_records as _late_records,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


_DIRTY_TREE_PARK = (
    "{mentions} worktree has {count} uncommitted change(s) after `git rebase "
    "{base_ref}`; refusing to push or hand back to validating with a dirty "
    "tree."
)


_UNREADABLE_TREE_PARK = (
    "{mentions} nothing could read what the worktree is carrying after `git "
    "rebase {base_ref}`, so it cannot be proved clean. A reading that "
    "established nothing names no paths, which is exactly what an empty tree "
    "names too -- and the reviewer this round hands to reads the checkout "
    "directly, so an uncommitted edit waved through here becomes a vote "
    "against content the pull request does not carry. Nothing was pushed and "
    "no round was counted. Repair the checkout so its status reads, and the "
    "next tick rebases it again."
)


_UNREADABLE_HEAD_PARK = (
    "{mentions} `git rebase {base_ref}` reported clean and nothing could then "
    "read the commit the worktree is standing on. Read as \"already up to "
    "date\" the round would go back to validating without anyone knowing "
    "whether the rebase left a rewritten head the pull request never "
    "received -- and the reviewer would vote on the head it already has. "
    "Nothing was pushed and no round was counted. Repair the checkout and the "
    "next tick rebases it again."
)


_DIRTY_WORKTREE = "dirty_worktree"


def _publish_clean_rebase(
    ctx: _models._ConflictContext,
    wt: Path,
    replayed: _models._Replayed,
    conflict_round: int,
    pr_number,
) -> None:
    """Dispose of a clean `git rebase <remote>/<base>` outcome.

    Parks on a tree nothing proved clean and on a head nothing could read;
    flips to `validating` without a push when HEAD did not move (no-op
    rebase, still counted against the cap); or force-pushes the rebased head
    and hands the round on (`transitions._hand_resolved_round_to_validating`). A
    push the size gate holds ends the tick there, and one that fails parks.

    `replayed` is what the caller read while the branch still stood where it
    did: the head this push is leased against, and the fork point that head's
    contribution was read over.
    """
    spec = ctx.spec
    before_sha = replayed.head
    if _unprovable_tree(ctx, wt):
        return
    after_sha = _verification_probes._head_sha(wt)
    if not after_sha:
        log.error(
            "issue=#%d resolving_conflict: could not read the head a clean "
            "`git rebase %s/%s` left; refusing to flip to validating over a "
            "checkout nobody read",
            ctx.issue.number, spec.remote_name, spec.base_branch,
        )
        _conflict_parks._park_conflict(
            ctx,
            _UNREADABLE_HEAD_PARK.format(
                mentions=config.HITL_MENTIONS, base_ref=_base_ref(spec),
            ),
            reason=_state._REASON_UNREADABLE_HEAD,
            once=True,
        )
        return
    if after_sha == before_sha:
        _flip_base_up_to_date(ctx, wt, conflict_round, pr_number, after_sha)
        return
    _replay_records._records_the_replayed_commit(ctx, replayed, after_sha)
    published = _late_push._publishes(
        _late_records._gate(ctx.gh, spec, ctx.issue, ctx.state, wt),
        _naming._resolve_branch_name(ctx.state, spec, ctx.issue.number),
        _late_gate_models._Entered(
            head=before_sha or "", reconciling=True,
            candidate=after_sha,
            spends=_transitions._settles_the_held_round(
                _transitions._BASE_REBASED_CLEAN, after_sha,
            ),
            rewrite=_evidence._rewritten(
                ctx, wt, replayed, after_sha, pr_number,
            ),
        ),
    )
    if published.held:
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return
    if not published.landed:
        _conflict_parks._park_conflict(
            ctx,
            f"{config.HITL_MENTIONS} git push failed after auto-rebasing "
            f"`{spec.remote_name}/{spec.base_branch}`; "
            "see orchestrator logs.",
            reason="push_failed",
        )
        return
    _replay_records._forgets_the_replay(ctx.state)
    _transitions._hand_resolved_round_to_validating(
        ctx, conflict_round, pr_number,
        outcome=_transitions._BASE_REBASED_CLEAN, sha=after_sha,
    )


def _base_ref(spec: _config_models.RepoSpec) -> str:
    """The remote-tracking ref this stage rebases onto."""
    return f"{spec.remote_name}/{spec.base_branch}"


def _unprovable_tree(ctx: _models._ConflictContext, wt: Path) -> bool:
    """Refuse a clean-rebase exit over a tree nothing proved clean.

    Asked once, ahead of BOTH clean-rebase exits -- the no-op flip and the
    rebased-head push -- because the no-op is the one that carries the
    worktree into `validating` untouched, where the reviewer agent reads the
    tree directly. An untracked file a crashed tick left behind, which a clean
    `git rebase` can step over, would put the reviewer's vote against content the
    pull request does not have. A status that would not read refuses as well.
    """
    tree = _worktree_status._worktree_status(wt)
    if tree.is_clean:
        return False
    base_ref = _base_ref(ctx.spec)
    if tree.readable:
        _conflict_parks._park_conflict(
            ctx,
            _DIRTY_TREE_PARK.format(
                mentions=config.HITL_MENTIONS,
                count=len(tree.paths),
                base_ref=base_ref,
            ),
            reason=_DIRTY_WORKTREE,
        )
        return True
    log.error(
        "issue=#%d resolving_conflict: could not prove the worktree clean "
        "after `git rebase %s`; refusing to push or flip",
        ctx.issue.number, base_ref,
    )
    _conflict_parks._park_conflict(
        ctx,
        _UNREADABLE_TREE_PARK.format(
            mentions=config.HITL_MENTIONS, base_ref=base_ref,
        ),
        reason=_state._REASON_UNREADABLE_WORKTREE,
        once=True,
    )
    return True


def _flip_base_up_to_date(
    ctx: _models._ConflictContext, wt: Path, conflict_round: int, pr_number, after_sha,
) -> None:
    """Hand a no-op base rebase (branch already current) back to `validating`.

    Counts the round and does NOT stamp `last_conflict_resolved_at`: nothing
    was resolved.

    No push stands behind the flip, so the checkout is proven the issue's own
    first and again immediately before the label; one that is not raises
    `naming.BranchRefused` with nothing counted and the label as it stands. The
    count is written only behind the label, so a refusal at the second proof
    leaves the round's event already offered.
    """
    _worktree_creation._proven_checkout(ctx.spec, ctx.issue.number, wt, rebasing=True)
    log.info(
        "issue=#%d resolving_conflict: branch already up-to-date with %s/%s",
        ctx.issue.number, ctx.spec.remote_name, ctx.spec.base_branch,
    )
    _stages_the_no_op_round(ctx, conflict_round)
    _transitions._emit_conflict_round_incremented(
        ctx,
        pr_number=int(pr_number),
        new_round=conflict_round + 1,
        outcome="base_up_to_date",
        sha=after_sha,
    )
    _conflict_parks._left_unparked(ctx)
    _worktree_creation._proven_checkout(ctx.spec, ctx.issue.number, wt, rebasing=True)
    ctx.gh.set_workflow_label(ctx.issue, WorkflowLabel.VALIDATING)
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)


def _stages_the_no_op_round(ctx: _models._ConflictContext, conflict_round: int) -> None:
    """Stage the round a no-op rebase counts: no replay left to finish, review restarted, the round spent."""
    _replay_records._forgets_the_replay(ctx.state)
    ctx.state.set(_pinned_keys.REVIEW_ROUND, 0)
    ctx.state.set(_pinned_keys.CONFLICT_ROUND, conflict_round + 1)


def _resolve_conflicts_with_agent(
    ctx: _models._ConflictContext,
    conflicted_files,
    before_sha: str,
    conflict_round: int,
) -> None:
    """Resume the dev session to resolve real rebase content conflicts.

    A run that held the tick returns with its result unwritten and whatever it
    committed left in the checkout.
    """
    spec = ctx.spec
    fix_prompt = _prompts._build_conflict_resolution_prompt(
        f"{spec.remote_name}/{spec.base_branch}", conflicted_files,
    )
    run = _resume._run_conflict_resume(ctx, fix_prompt)
    if run.paused:
        return
    _outcomes._post_conflict_resolution_result(
        ctx, run, before_sha, conflict_round,
        force_with_lease=before_sha or None,
    )
