# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The refresh-time route a PR-having worktree takes back to merge-ready.

This is the workflow's base-rewrite coordinator, entered from the per-tick
refresh beside it under the issue's writer claim that refresh holds, and only
over a pinned record that refresh admitted under it -- a refused one, read
back empty, would name no pull request and no anchor to recover. It holds
no git and no GitHub write of its own; what it owns is the order the git
`base_sync` owners below it and the publication beside it are called in, and
that order is the contract. Every gate in ``eligibility`` is asked before
``startup`` is allowed to move HEAD, because each of them is a reason the
worktree must be left exactly as the last tick published it. Crash recovery is
settled before a new rebase is begun, so an anchor an earlier tick pinned is
never rewritten out from under the comparison that would have resolved it --
and a recovery that took the anchor down has the refresh's own selection
asked again before any rebase behind it, since the anchor is what set the
rest of that selection aside. Only then does ``startup`` anchor and run the
rebase, and only a rebase that returns a known pre-rebase SHA reaches the
publication -- the failure paths have already routed themselves to
``conflicts`` or to a park.

The ordinary publication is the workflow's own (``rewrite_publication``): the
candidate the git owner reads, the size and transfer gates it passes before
any push -- and the handoff of a replay they route to an adjudication
(``rewrite_takeover``) -- the exact-candidate push, and the shared finish of
what landed. A reply to a park of this refresh's that let the rebase start is
recorded read here, where it only asked for the retry, in the anchor's own
write (``rewrite_replies``). So is the recovery of an attempt an earlier tick left
(``rewrite_recovery``): the order its classification and refusals are asked
in, the retry of a replay the crash kept off the pull request
(``rewrite_retry``), which publishes and finishes exactly as the ordinary
publication does, and the finish of a push the recovery finds already landed
(``rewrite_landed``), which is observed rather than pushed again and handed to
the same finish. Both of the refresh's entries here take the request it built
(``models._AutoRebaseRequest``) and derive the attempt's context from it on
entry, so the label and the recovery anchor every gate reads are the ones
standing when the route begins.
"""
from __future__ import annotations

from github.PullRequest import PullRequest

from orchestrator import config
from orchestrator.git.base_sync import (
    eligibility,
    recovery as _recovery,
    refresh_selection,
    startup,
)
from orchestrator.git.base_sync.models import (
    _AutoRebaseContext,
    _AutoRebaseRequest,
)
from orchestrator.git.base_sync.state import _PENDING_PUSH_SHA, _REASON_AUTO_BASE_REBASE_FAILED
from orchestrator.git.verification import probes
from orchestrator.workflow.engine import (
    repair_parks,
    report_delivery,
    rewrite_landing_moved as _landing_moved,
    rewrite_publication as _rewrite_publication,
    rewrite_recovery as _rewrite_recovery,
    rewrite_replies as _rewrite_replies,
)
from orchestrator.workflow.stages.implementing import late_approval_reading, late_fix_report
from orchestrator.workflow.state import WorkflowLabel


def _publish_auto_rebase_from_pr(
    context: _AutoRebaseContext, pr: PullRequest, consumed_comment_id: int | None,
) -> None:
    """Complete the recovery / rebase / publish phase for an opened PR."""
    if _held_for_fix_report(context):
        return
    recovery = _rewrite_recovery.decides(context, consumed_comment_id)
    if not recovery.should_continue:
        return
    if _held_past_the_anchor(context):
        return
    if not eligibility._normal_auto_rebase_can_start(context):
        return

    # The retry the reply asked for is staged read before the anchor's write
    # spends the reply, so the two land together: past it the watermark no
    # longer says which replies were the retry.
    released = _rewrite_replies.released_by(context.state, recovery.consumed_comment_id)
    _rewrite_replies.records_the_retry(context.gh, context.issue, context.state, released)
    before_sha = startup._start_auto_rebase(
        context, pr, recovery.consumed_comment_id,
    )
    if before_sha is None:
        return

    _rewrite_publication.publishes(context, before_sha)


def _held_past_the_anchor(context: _AutoRebaseContext) -> bool:
    """Whether a record the anchor set aside holds the branch, now that the recovery let the tick go on.

    The refresh chose this worktree beside a standing anchor, so only the late
    claims were asked to hold it (`refresh_selection._state_holds_the_branch`):
    the anchor was this refresh's own interrupted work, and every other record
    was left for the recovery to reach the checkout past. A recovery that lets
    the tick go on has taken the anchor down -- the clear of an attempt that
    never started, or the retirement of a landed head the base advanced past
    again -- so a rebase begun now is a new rewrite with no anchor beside it,
    and the refresh's selection is asked again of the comment as the recovery
    left it. A developer report recorded and not yet settled -- a refresh of
    the landed head's report among them -- holds it as it holds an unanchored
    branch: the report reconciliation ahead of the next handler settles the
    report on the head it is about, and the refresh behind that rebases, as an
    uninterrupted journey's would. A reply the recovery did not spend is left
    unspent for that rebase.
    """
    if not context.pending_pre_rebase_sha:
        return False
    return refresh_selection._issue_skips_base_sync(
        context.issue, context.issue.number, context.state, context.worktree,
    )


def _answers_an_anchor_under_a_park(context: _AutoRebaseContext) -> None:
    """Answer an anchor a park stands over, and start nothing else.

    The pull request is asked first, whichever park stands. One that merged or
    closed ends the attempt's whole handoff there, and a park this refresh
    left is owed that as much as a stage's: the anchor holds back the handler
    that finalizes the issue, and a park waiting on a reply nobody needs to
    send would hold it for good.

    Past a pull request that reads open, only a stage's park is owed the
    recovery, with no reply spent. Whatever the recovery hands back, no rebase
    of this tick's follows it: the park is still a stage's, and rebasing past
    one is what the retry decision exists to prevent. A park this refresh left
    goes on waiting for its reply.
    """
    if not context.pending_pre_rebase_sha:
        return
    if eligibility._open_auto_rebase_pr(context) is None:
        return
    if eligibility._answers_only_the_anchor(context) and not _held_for_fix_report(context):
        _rewrite_recovery.decides(context, None)


def _held_for_fix_report(context: _AutoRebaseContext) -> bool:
    """Leave the original fix for its developer, including while a resume has cleared its park.

    A report that describes the replay is kept with its anchor whenever the
    checkout's HEAD would not read: a head nobody could read is no evidence
    the replay was lost, so the tick holds with nothing abandoned, parked or
    announced, and the next poll reads it again.
    """
    if context.label != WorkflowLabel.FIXING:
        return False
    if not context.pending_pre_rebase_sha:
        return late_fix_report.needs_report(context.state)
    if not late_approval_reading.report_required(context.state):
        return False
    recovery = _recovery._recovery_context(context)
    replay = recovery.pending_rewrite.sha
    branch = context.state.get("branch")
    head = None
    if late_fix_report.describes_candidate(context.state, context.spec.slug, branch, replay):
        head = probes._head_sha(context.worktree)
        if head == replay:
            return False
    decided_on = context.state.synced
    if head != "" and _landing_moved.abandons_unproved(recovery) and context.state.synced == decided_on:
        _park_for_held_fix(context)
    return True


def _park_for_held_fix(context: _AutoRebaseContext) -> None:
    """Keep the operator's reply pending while this anchor still owns the checkout."""
    anchor = f"An interrupted base rebase also owns this checkout (anchor `{context.pending_pre_rebase_sha}`)."
    state = context.state
    state.set(report_delivery.UNREPORTED_WORK, True)
    notice = repair_parks.FixReportRepair(
        _REASON_AUTO_BASE_REBASE_FAILED, anchor,
        f"{config.HITL_MENTIONS} the fix for PR #{context.pr_number} is waiting for its developer report. "
        f"{anchor} Check the local branch and PR head against that attempt. Preserve the unpublished fix, "
        "clear the reconciled `pending_auto_base_rebase_*` fields on the pinned issue comment, "
        "and reply here so the developer can finish its report.",
    )
    notice.park(context.gh, context.issue, state)


def _sync_unreadable_pr_worktree(request: _AutoRebaseRequest) -> None:
    """Answer an anchor over a checkout whose lag against base cannot be read.

    Asked on the same gates, in the same order, as the ordinary PR sync -- an
    ineligible label is still the recovery's own ineligible road, a pull
    request that ended or would not read is still answered as it is there
    whichever park stands, a park some stage left is still answered past with
    the recovery alone, and a park this refresh left is still waiting on a
    reply. Only the step past them differs. There is no lag to route on and no head worth comparing, so
    nothing is fetched and nothing is classified: the recovery takes its
    fail-closed abort directly, with what it owes over that abort's reset
    (`rewrite_recovery.answers_an_unreadable_checkout`).
    """
    context = request.to_context(_PENDING_PUSH_SHA)
    if not eligibility._auto_rebase_label_is_eligible(context, _landing_moved.abandons_unproved):
        return
    retry = eligibility._auto_rebase_retry_decision(context)
    if eligibility._open_auto_rebase_pr(context) is None:
        return
    if not (retry.should_continue or eligibility._answers_only_the_anchor(context)):
        return
    if not _held_for_fix_report(context):
        _rewrite_recovery.answers_an_unreadable_checkout(context, retry.consumed_comment_id)


def _sync_pr_worktree_to_base(request: _AutoRebaseRequest) -> None:
    """Bring a behind-base PR-having issue back to merge-ready.

    On a clean rebase: rebase the worktree onto `origin/<base>`, push
    with `--force-with-lease` pinned to the pre-rebase SHA (so a
    concurrent foreign update on the remote PR branch rejects the
    push instead of being clobbered), reset `review_round` to 0, post
    an informational PR notice, make the report debt the landed head
    is owed durable with the announcement, ahead of clearing the
    attempt, and relabel to `validating` so the reviewer re-runs
    against the rewritten head -- whose report the validating hold
    asks the developer for first. Where the pinned comment has no room
    for that debt, measured on the whole announcement write and on the
    comment as it stands, none of
    the notice, announcement, or relabel happens: the push is kept, the
    attempt stands, and the issue parks `auto_base_rebase_unrecorded_debt`
    until somebody makes room and replies, which brings the recovery
    back to finish the route. Docs do not run on
    this exit -- the single docs pass runs after the next reviewer
    approval via the final-docs handoff to `documenting` in
    `_handle_validating`. This is the only safe pattern for PR-having
    worktrees, since a local-only rebase without a push would diverge
    local HEAD from `pr.head.sha` and break every downstream gate
    that compares the two.

    Only when the rebase actually leaves conflicted files do we
    relabel to `resolving_conflict`: the handler then drives the dev
    agent to resolve the conflict, pushes, and bounces back to
    `validating`. This reserves the `resolving_conflict` label for
    real rebase conflicts (or an operator manual application) and
    keeps the merely-behind-base case off it -- the label no longer
    flips on a clean sibling-PR merge that the orchestrator can
    auto-rebase. `_handle_in_review` is also permanently manual-
    merge-only and just parks awaiting human attention on an
    unmergeable PR.

    Skipped (label stays put, no PR notice, no push) when:

    * The label is not one the refresh drives (only `validating` /
      `documenting` / `in_review` / `fixing`); `resolving_conflict`
      itself is also skipped because the handler runs this tick anyway
      and will do the rebase regardless.

    * `awaiting_human=True`. The orchestrator already parked the issue
      and an attempted auto-rebase here would either re-open work that
      the human is meant to resolve or undermine the
      `MAX_REVIEW_ROUNDS` / `MAX_CONFLICT_ROUNDS` caps that exist
      precisely to require human intervention after repeated failures.

    * The PR is no longer open. A merged PR advances `origin/<base>`,
      so the still-validating / still-in_review / still-fixing
      worktree pointed at the now-stale branch is naturally behind
      base; without this gate the refresh would push, post an
      "auto-rebased" notice, and relabel to `validating` on a PR the
      next handler call would finalize to `done`. Same for closed-
      without-merge if base advanced concurrently (handler would
      finalize to `rejected`). Leave terminal PR state to the
      existing stage logic. A `gh.get_pr` failure is treated as
      "leave it alone" -- the handler can retry on the next tick from
      a stable label rather than racing a half-known PR state from
      refresh.

    The watermark bump in `_handle_in_review`'s analogous unmergeable
    detour is deliberately NOT replicated here. That bump is safe
    in_review-side because `_handle_in_review` has already scanned new
    comments before the relabel (anything past the watermark has been
    consumed by the fix-loop or filtered as orchestrator-authored).
    The refresh-time flow runs BEFORE any handler scans comments, so
    `latest_comment_id` may include unread human "do not merge" /
    fix-request comments; advancing the watermark here would silently
    mark them consumed and later validation / merge would skip them.
    The orchestrator's own PR notice we just posted is filtered out
    via `orchestrator_comment_ids` on the next `_handle_in_review`
    scan, so leaving the watermark alone does not cause the
    orchestrator to "see" its own message as fresh feedback. The
    `pending_fix_*` bookmarks recorded by an `in_review` -> `fixing`
    route are similarly left untouched: the next handler that resumes
    that route still finds them, and a stale bookmark on a now-
    `validating` issue is harmless (the reviewer pass clears it
    naturally when it next bounces to `fixing`).

    Dirty worktrees abort the push: a pre-existing uncommitted edit
    would otherwise be force-pushed alongside the rebase result, and
    the validating reviewer would then vote on a tree that does NOT
    match the PR head. Mirrors `_handle_resolving_conflict`'s refuse-
    to-publish-an-incomplete-branch rule. A push failure (the lease
    rejection most commonly surfaces a diverged or crash-recovery
    branch) leaves the label alone too; the next tick can retry once
    the underlying divergence is reconciled.
    """
    context = request.to_context(_PENDING_PUSH_SHA)
    if not eligibility._auto_rebase_label_is_eligible(context, _landing_moved.abandons_unproved):
        return

    retry = eligibility._auto_rebase_retry_decision(context)
    if not retry.should_continue:
        _answers_an_anchor_under_a_park(context)
        return
    pr = eligibility._open_auto_rebase_pr(context)
    if pr is None:
        return

    _publish_auto_rebase_from_pr(context, pr, retry.consumed_comment_id)
