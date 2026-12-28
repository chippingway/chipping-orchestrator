# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The rebase itself, and what has to precede it.

Both fetches go through the hardened authenticated path rather than a plain
`git fetch`, and both park on failure instead of proceeding: measuring a
worktree against a stale `<remote>/<branch>` ref would report a branch someone
else pushed to as in-sync, and rebasing onto a stale `<remote>/<base>` would
produce a branch that is already behind the moment it lands.

`merge_attempt` is emitted for every attempt including the failures, because
the audit trail of what the base rebase did is the record an operator reads
when a PR keeps bouncing back here. The disposition after it splits three ways:
a clean rebase publishes, a failure that named no conflicted files parks
(without files there is nothing to hand a dev), and real content conflicts go
to the agent.

Ahead of the rebase, and of the `MAX_CONFLICT_ROUNDS` cap that refuses it, a
report this issue recorded and has not settled is settled, so neither a
rewrite nor a cap park ever lands over a report still owed. A branch in sync
with its remote is asked earlier still, ahead of the reply wait. Last of all,
behind that settlement and the replay record's write, the checkout is proven
the issue's own again, so a tree switched onto the flat branch meanwhile is
never replayed onto the base.
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator import config
from orchestrator.git import branch_transport as _branch_transport
from orchestrator.git.base_sync import pre_pr as _base_sync_pre_pr
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.stages.conflicts import (
    evidence as _evidence,
    models as _models,
    parks as _conflict_parks,
    publication as _publication,
    replay_records as _replay_records,
    resume_reports as _resume_reports,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")


def _fetch_pr_branch(
    ctx: _models._ConflictContext, wt: Path, branch: str,
) -> bool:
    """Fetch `<remote>/<branch>` into the worktree. Returns False (after
    parking) on fetch failure, True otherwise."""
    spec = ctx.spec
    fetch_branch = _branch_transport._authed_fetch(
        spec,
        f"+refs/heads/{branch}:refs/remotes/{spec.remote_name}/{branch}",
        cwd=wt,
    )
    if fetch_branch.returncode == 0:
        return True
    log.error(
        "issue=#%d branch fetch failed in resolving_conflict: %s",
        ctx.issue.number, (fetch_branch.stderr or "").strip(),
    )
    _conflict_parks._park_conflict(
        ctx,
        f"{config.HITL_MENTIONS} `git fetch {spec.remote_name} {branch}` "
        "failed during conflict resolution; see orchestrator logs.",
        reason=_state._REASON_FETCH_FAILED,
        # Said once. A settled round is retried through this fetch every tick,
        # so a branch that goes on failing would bury the notice an operator
        # has to act on under a fresh copy of itself.
        once=True,
    )
    return False


def _fetch_base_ref(ctx: _models._ConflictContext, wt: Path) -> bool:
    """Fetch `<remote>/<base>` into the worktree. Returns False (after
    parking) on fetch failure, True otherwise."""
    spec = ctx.spec
    fetch_base = _branch_transport._authed_fetch(
        spec,
        f"+refs/heads/{spec.base_branch}:"
        f"refs/remotes/{spec.remote_name}/{spec.base_branch}",
        cwd=wt,
    )
    if fetch_base.returncode == 0:
        return True
    log.error(
        "issue=#%d base fetch failed in resolving_conflict: %s",
        ctx.issue.number, (fetch_base.stderr or "").strip(),
    )
    _conflict_parks._park_conflict(
        ctx,
        f"{config.HITL_MENTIONS} "
        f"`git fetch {spec.remote_name} {spec.base_branch}` "
        "failed during conflict resolution; see orchestrator logs.",
        reason=_state._REASON_FETCH_FAILED,
        # Said once, exactly as the branch fetch above is. A fetch that failed
        # is a reading nobody can answer, so every tick after this one retries
        # it -- and a remote that stays unreachable would otherwise put a
        # fresh notice on the thread each poll.
        once=True,
    )
    return False


def _settles_the_saved_report(
    ctx: _models._ConflictContext, sync: _models._WorktreeSync,
) -> bool:
    """Settle a saved report of the head the pull request carries, behind the edit; True where still owed.

    Only over a checkout in sync with its remote: one ahead of it carries
    commits the recovered push publishes under its own guards, and the report
    of those is settled behind that push, ahead of the rebase
    (`resume_reports._holds_the_saved_report`).
    """
    return not sync.ahead and _resume_reports._holds_the_saved_report(ctx)


def _capped(ctx: _models._ConflictContext, conflict_round: int) -> bool:
    """Park a branch that has spent every round the cap allows it.

    The loop this ends genuinely cannot converge on its own: a pull request no
    amount of rebasing makes mergeable would spawn a dev run every tick
    forever. Escaping it is a human's move -- relabel off
    `workflow:resolving_conflict`, or comment, which the awaiting-human resume
    picks up.
    """
    if conflict_round < config.MAX_CONFLICT_ROUNDS:
        return False
    _conflict_parks._park_conflict(
        ctx,
        f"{config.HITL_MENTIONS} auto-conflict-resolution still failing "
        f"after {conflict_round} round(s) "
        f"(`MAX_CONFLICT_ROUNDS={config.MAX_CONFLICT_ROUNDS}`); manual "
        "intervention needed.",
        reason="conflict_cap",
    )
    return True


def _rebase_and_dispose(
    ctx: _models._ConflictContext, pr_number, conflict_round: int, wt: Path,
) -> None:
    """Rebase the worktree onto base, emit `merge_attempt`, and dispose.

    A clean rebase routes to `_publish_clean_rebase`; a rebase that failed
    without listing conflicted files parks; real content conflicts hand to
    `_resolve_conflicts_with_agent`.

    The pre-rebase head is read BEFORE any of that, and a reading that failed
    stops the tick. It is not bookkeeping: it is the head both exits lease
    their force-push against, and the size gate reads "no head" as a caller
    that established none and pins the push to whatever the pull request is
    standing on when it looks -- so a commit somebody else landed while the
    rebase or the dev run was in flight becomes the lease and is
    force-overwritten by work that was never proved against it. Refused here,
    nothing is rebased, no agent is spawned over a checkout nobody could read,
    and the next tick reads it again.

    The fork point that head's contribution is read over is taken in the same
    breath, and it is the other half of the same rule: a rebase replays the
    branch onto a base that has moved, so the base the replaced commit was
    read over is gone from the branch the moment the replay lands and no
    reading afterwards could recover it. Together they are what tells the gate
    that a change a human already adjudicated is the change the rebased commit
    still carries. A reading that failed costs the evidence and nothing else
    -- the rebase runs, and the commit it produces is measured like any other.

    Both go down DURABLY before the replay, beside the pull request they are
    being made against, and only for a branch standing on the commit this
    issue exempts. The tick that runs a rebase is not always
    the tick that publishes one: a crash between the replay and the size gate
    leaves the rebased commit on the branch, unpushed, with nothing on the
    comment saying a rebase is what put it there -- and no reading of the
    branch afterwards tells it from a resolution an agent wrote.

    A report this issue recorded and has not settled is settled first
    (`resume_reports._holds_the_rewrite`), and while it cannot be nothing is
    rebased: settled after the rebase, it would be bound to the head the
    rebase left rather than to the commit it describes. The cap is asked
    behind it, so a counter that has spent every round still settles the
    report it owes before it parks.

    The checkout this stage proved before it worked in it is proven the
    issue's own again last before the rebase (`creation._proven_checkout`),
    since the report settlement and the replay record's write run between
    the two: a tree switched onto the flat branch in that window raises
    `naming.BranchRefused` with its branch unreplayed.
    """
    if _resume_reports._holds_the_rewrite(ctx) or _capped(ctx, conflict_round):
        return
    spec = ctx.spec
    before_sha = _verification_probes._head_sha(wt)
    if not before_sha:
        _conflict_parks._park_unreadable_head(ctx)
        return
    replayed = _evidence._replayed(spec, wt, before_sha)
    _replay_records._records_the_replay(ctx, replayed, pr_number)
    _worktree_creation._proven_checkout(spec, ctx.issue.number, wt, rebasing=True)
    succeeded, conflicted_files = _base_sync_pre_pr._rebase_base_into_worktree(
        spec, wt,
    )
    ctx.gh.emit_event(
        "merge_attempt",
        issue_number=ctx.issue.number,
        stage="resolving_conflict",
        pr_number=int(pr_number),
        sha=before_sha or None,
        method="base_rebase",
        result=_merge_result(succeeded, conflicted_files),
        conflict_round=conflict_round,
        review_round=int(ctx.state.get(_pinned_keys.REVIEW_ROUND) or 0),
        retry_count=ctx.state.get(_pinned_keys.RETRY_COUNT),
    )

    if succeeded:
        _publication._publish_clean_rebase(
            ctx, wt, replayed, conflict_round, pr_number,
        )
        return

    if not conflicted_files:
        _conflict_parks._park_conflict(
            ctx,
            f"{config.HITL_MENTIONS} "
            f"`git rebase {spec.remote_name}/{spec.base_branch}` "
            "failed without listing conflicted files; manual intervention "
            "needed.",
            reason="rebase_failed_no_files",
        )
        return

    _publication._resolve_conflicts_with_agent(
        ctx, conflicted_files, before_sha, conflict_round,
    )


def _merge_result(succeeded: bool, conflicted_files) -> str:
    """Map a base-rebase outcome to the `merge_attempt` event's `result`."""
    if succeeded:
        return "success"
    return "conflict" if conflicted_files else "failed"
