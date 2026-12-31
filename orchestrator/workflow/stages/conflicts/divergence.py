# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Diverged-worktree admission and commit-pinned recovery publication.

Recovery hands the size gate its original lease, and settles the conflict
round only after the push lands and the checkout has caught up with the base as last
fetched. What licenses a force-push over divergence, and what a recovered push owes,
is in
`docs/state-machine.md#_handle_resolving_conflict-label-workflowresolving_conflict`.
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git import commit_counts as _commit_counts
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.workflow.stages.conflicts import (
    evidence as _evidence,
    guards as _guards,
    models as _models,
    parks as _conflict_parks,
    recovery_guards as _recovery_guards,
    replay_records as _replay_records,
    report_debt as _report_debt,
    transitions as _transitions,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_push as _late_push,
    late_records as _late_records,
)

log = logging.getLogger("orchestrator.workflow")


def _guard_diverged_worktree(
    ctx: _models._ConflictContext, pr, sync: _models._WorktreeSync,
) -> _models._DivergeDecision:
    """Decide the fate of a worktree behind its branch's fetched tip; one that is not goes on with no lease.

    When `behind > 0` the worktree is normally stale or diverged and we refuse
    the force-push, park, and return a parked decision. An exception yields a
    lease pinned to the pull request's head instead: a worktree a record this stage
    left accounts for (`evidence._replays_the_publication`,
    `evidence._resumes_the_publication`), or one taken for an unpushed rebase on three
    checks -- it is ahead of that tip too, the pull request's head is the one this
    issue recorded, and it contains the fetched base.
    """
    if sync.behind <= 0:
        return _models._DivergeDecision(parked=False)

    if (
        sync.ahead > 0
        and _guards._pr_head_orchestrator_produced(ctx.state, pr)
        and _guards._already_rebased_onto_base(ctx.spec, sync.worktree)
    ):
        log.info(
            "issue=#%d resolving_conflict: worktree already rebased onto "
            "%s/%s and ahead of a stale orchestrator-produced PR head "
            "(`%s`); force-publishing instead of parking",
            ctx.issue.number, ctx.spec.remote_name, ctx.spec.base_branch,
            pr.head.sha[:8],
        )
        return _models._DivergeDecision(parked=False, publish_lease=pr.head.sha)

    if _evidence._replays_the_publication(ctx, sync.worktree, pr):
        log.info(
            "issue=#%d resolving_conflict: worktree carries the replay this "
            "stage recorded over PR head `%s`; force-publishing instead of "
            "parking",
            ctx.issue.number, pr.head.sha[:8],
        )
        return _models._DivergeDecision(parked=False, publish_lease=pr.head.sha)

    if _evidence._resumes_the_publication(ctx, sync.worktree, pr):
        log.info(
            "issue=#%d resolving_conflict: worktree carries the publication a "
            "body edit's resume recorded over PR head `%s`; force-publishing "
            "instead of parking",
            ctx.issue.number, pr.head.sha[:8],
        )
        return _models._DivergeDecision(parked=False, publish_lease=pr.head.sha)

    _park_diverged_worktree(ctx, pr, sync)
    return _models._DivergeDecision(parked=True)


def _park_diverged_worktree(
    ctx: _models._ConflictContext, pr, sync: _models._WorktreeSync,
) -> None:
    """Park a stale / diverged worktree: force-pushing the local state would
    clobber the real PR head.

    Said once where the same refusal recurs: it stands in front of the
    awaiting-human resume, so no reply keeps a later tick from meeting it again.
    """
    spec = ctx.spec
    pr_head_short = pr.head.sha[:8]
    _conflict_parks._park_conflict(
        ctx,
        f"{config.HITL_MENTIONS} worktree on `{sync.branch}` is {sync.ahead} "
        f"ahead and {sync.behind} behind `{spec.remote_name}/{sync.branch}` "
        f"(PR head `{pr_head_short}`); refusing to rebase a stale "
        "or diverged branch -- force-pushing the local state would "
        "clobber the real PR head. Manual intervention needed.",
        reason="diverged_branch",
        once=True,
    )


def _push_recovered_commits(
    ctx: _models._ConflictContext,
    sync: _models._WorktreeSync,
    conflict_round: int,
    pr_number,
    publish_lease: str | None,
) -> bool:
    """Push the commits the worktree carries ahead of its branch's fetched tip.

    Leased against `publish_lease`, or, where the divergence guard named none,
    against the tip the ahead/behind comparison was taken against.

    Returns True when the tick is fully handled. False -- continue to the base rebase -- only where the push
    landed, the probe ahead of it did not count the worktree level with base (`_still_behind_base`, a count git
    could not give included), and no report debt the comment has no room for holds the head it left.
    """
    wt = sync.worktree
    lease = publish_lease or sync.fetched_tip
    if _recovery_guards._parked_dirty_recovery(ctx, wt) or _recovery_guards._parked_unpinnable_recovery(
        ctx, sync, lease,
    ):
        return True
    log.info(
        "issue=#%d resolving_conflict: pushing %d recovered commit(s) "
        "ahead of %s/%s before attempting base rebase",
        ctx.issue.number, sync.ahead, ctx.spec.remote_name, sync.branch,
    )
    # Probed BEFORE the push, since a hold has to be told which round it would complete.
    #
    # A branch still behind base has not finished a round. Flipping to validating
    # there hands the reviewer a still-behind head and spends a round on a rebase
    # that never ran, and under a low cap the real rebase pass can be blocked by it.
    still_behind = _still_behind_base(wt, _base_ref(ctx.spec))
    recovered_sha = _verification_probes._head_sha(wt)
    if _recovery_guards._parked_unnameable_push(
        ctx, sync, recovered_sha,
    ) or _recovery_guards._parked_undescribed_push(ctx, recovered_sha):
        return True
    published = _late_push._publishes(
        _late_records._gate(ctx.gh, ctx.spec, ctx.issue, ctx.state, wt),
        sync.branch,
        _late_gate_models._Entered(
            head=lease, reconciling=True,
            spends=_recovered_round(still_behind, recovered_sha),
            candidate=recovered_sha,
            rewrite=_evidence._recovered(
                ctx, wt, lease, recovered_sha, pr_number,
            ),
        ),
    )
    if not published.landed:
        _refused_the_recovery(ctx, published.held)
        return True
    if still_behind != 0:
        log.info(
            "issue=#%d resolving_conflict: pushed %d recovered commit(s) "
            "but worktree still %d behind %s; recording the report debt of "
            "the head it left before the base rebase",
            ctx.issue.number, sync.ahead, still_behind, _base_ref(ctx.spec),
        )
        return not _report_debt._records_the_rewrite(ctx, recovered_sha)
    _replay_records._forgets_the_replay(ctx.state)
    _transitions._hand_resolved_round_to_validating(
        ctx, conflict_round, pr_number,
        outcome=_transitions._RECOVERED_PUSH, sha=recovered_sha,
    )
    return True


def _refused_the_recovery(
    ctx: _models._ConflictContext, held: bool,
) -> None:
    """Write what a held push left, or park a push that was allowed and then failed, its commits still on the branch."""
    if held:
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return
    _conflict_parks._park_conflict(
        ctx,
        f"{config.HITL_MENTIONS} git push of recovered conflict "
        "resolution failed; see orchestrator logs.",
        reason="push_failed",
    )


def _base_ref(spec: _config_models.RepoSpec) -> str:
    """The remote-tracking ref the behind-base probe counts against."""
    return f"{spec.remote_name}/{spec.base_branch}"


def _recovered_round(still_behind: int, recovered_sha: str):
    """What a recovered push leaves in the gate's write: its round, or its head.

    Only the push that FINISHES a round leaves that round. One whose branch the probe read
    as behind base is taken for a preamble to the rebase, which owns the round: recorded
    here too, that round would be closed by the resumed tick before the rebase has run.
    The preamble leaves the head it publishes instead, for its report debt
    (`report_debt`).
    """
    if still_behind:
        return _report_debt._owes_the_preamble(recovered_sha)
    return _transitions._settles_the_held_round(
        _transitions._RECOVERED_PUSH, recovered_sha,
    )


def _still_behind_base(wt: Path, base_ref: str) -> int:
    """Count commits on `base_ref` missing from HEAD, failing closed to 1.

    A count git could not give reads as "behind", so that no branch goes to
    `validating` as caught up with a base nothing compared it to.
    """
    behind = _commit_counts._commit_count(wt, f"HEAD..{base_ref}")
    return 1 if behind is None else behind
