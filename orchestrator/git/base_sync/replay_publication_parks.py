# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Keep an interrupted attempt whose publication or workflow label moved, or that names no publication at all.

Neither a reset nor a clear can be justified against another publication, or
against an anchor whose attempt recorded no terms to name one by.
The recovery leaves the checkout and pinned evidence intact, and
records a stranded park once so repeated ticks do not consume human replies.
Beside a live adjudication the stranded park asks for the record to be
reconciled rather than for the label back: that label is the adjudication's,
and its own guard restores it.
"""
from __future__ import annotations

from orchestrator import config
from orchestrator.git.base_sync import persistence
from orchestrator.git.base_sync.models import (
    _AutoRebaseRecoveryContext,
    _AutoRebaseRecoverySnapshot,
)
from orchestrator.git.base_sync.state import (
    _REASON_AUTO_BASE_REBASE_FAILED,
    log,
)
from orchestrator.typed_values import pinned_keys as _pinned_keys


def _park_foreign_publication_recovery(
    context: _AutoRebaseRecoveryContext,
    recovery_snapshot: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Park, without a reset, an attempt made for another publication.

    The interrupted tick recorded which pull request it rebased for and which
    stage it was entered from, and the issue no longer says either. Every road
    out of a recovery ends in the same tail -- a notice to the pull request
    this tick holds, an audit event filed under the stage this tick reads, and
    the anchor dropped -- so finishing here would attribute the dead tick's
    work to a publication it was never made for, and drop the one record that
    could ever say otherwise. The permit catches the same disagreement where
    there is a verdict to move; on an issue carrying none there is no permit,
    so this is the only reading that can.

    Nothing is reset. Which publication the branch belongs to is exactly what
    this tick cannot say, and putting the checkout back onto the anchor would
    throw the replay away to settle a question about the pull request rather
    than about the commit. The whole record stays pinned with it, so a human
    who repoints the issue back, or clears the record, hands the next tick
    something it can finish -- which is why the recovery context is asked
    first whether the park may go on (`persistence._proves_before_the_park`).
    """
    if not persistence._proves_before_the_park(context):
        return True
    recorded = context.pending_rewrite
    log.warning(
        "issue=#%d auto-rebase recovery: the interrupted attempt recorded PR "
        "#%d from %r and this issue now records PR #%d on %r; parking rather "
        "than finishing a route for a publication it was not made for",
        context.issue.number, recorded.pr_number, str(recorded.stage),
        context.pr_number, str(context.label),
    )
    persistence._park_auto_rebase_failure(
        context.gh,
        context.issue,
        context.state,
        message=(
            f"{config.HITL_MENTIONS} crash recovery for this issue's auto "
            f"rebase: the interrupted attempt was made against pull request "
            f"#{recorded.pr_number} from `{recorded.stage}`, and this issue "
            f"now records pull request #{context.pr_number} on "
            f"`{context.label}`. Finishing it would post the notice, file the "
            "audit event, and route the reviewer against a publication that "
            "attempt was never made for, so nothing was pushed and HEAD has "
            "not been reset. Put the issue back on the publication the rebase "
            "was made for -- or clear the `pending_auto_base_rebase_*` fields "
            "on the pinned comment -- then reply on this issue with anything "
            "to retry."
        ),
        reason=_REASON_AUTO_BASE_REBASE_FAILED,
    )
    return True


def _already_stranded(state) -> bool:
    """Whether this route's own stranded park is already standing.

    Two fields, and the anchor beside them is what makes the pair this park's
    own rather than any other auto-rebase failure's: every other road that
    ends on this reason resets the branch and clears the attempt first, so a
    comment still carrying one is one only this park could have left. The
    caller is on that road by definition, since the record is what brought it
    here.
    """
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    return state.get(_pinned_keys.PARK_REASON) == _REASON_AUTO_BASE_REBASE_FAILED


def _stranded_notice(context: _AutoRebaseRecoveryContext) -> str:
    """What the stranded park asks a human for, given who holds the label.

    Ordinarily the label back and a reply: the label is all that moved, and
    the recovery finishes the attempt once it is back. Under a live
    adjudication that road does not exist -- the adjudication's own guard puts
    `workflow:decomposing` straight back, and an attempt that provably
    described its replay would already have been handed to it
    (`workflow/engine/rewrite_takeover.py`). What is left is a record that
    does not agree with the adjudication, which only a human can reconcile;
    past that the adjudication runs and asks for its own decision. Read
    lazily, as every upward reach in this package is: the generation is the
    late domain's record.
    """
    from orchestrator.workflow.stages.decomposition import late_relabel as _late_relabel
    if _late_relabel._adjudicating(context.state):
        return (
            f"{config.HITL_MENTIONS} this issue's committed candidate is "
            f"under adjudication for its size on `{context.label}`, and an "
            "auto rebase's attempt is still pinned beside it that the "
            "adjudication could not take over -- the two records do not "
            "describe the same replay, or one of them cannot be read whole, "
            "and the orchestrator log names which. Nothing was reset and "
            "nothing was cleared. Relabelling does not help: the "
            "adjudication keeps its label. Reconcile the "
            "`pending_auto_base_rebase_*` and `late_rewrite_*` fields on the "
            "pinned comment by hand and clear this park's `awaiting_human` and "
            "`park_reason`; the next tick then adjudicates the candidate and "
            "asks for the usual decision on its verdict."
        )
    return (
        f"{config.HITL_MENTIONS} this issue was moved to "
        f"`{context.label}`, which the base refresh does not drive, while "
        "an auto rebase was still in flight for it -- the branch may be "
        "standing on a replay the pull request has never seen, and a "
        "permission granted for a push nobody made may still be "
        "outstanding. Nothing was reset and nothing was cleared, because "
        "this tick cannot say whether the checkout moved with the label. "
        "Put the issue back on the stage the rebase was made under and "
        "then reply on this issue to let the recovery finish it -- the "
        "label alone leaves this park standing -- or reconcile the "
        "`pending_auto_base_rebase_*` and `late_rewrite_*` fields on the "
        "pinned comment by hand."
    )


def _park_stranded_recovery(context: _AutoRebaseRecoveryContext) -> bool:
    """Hold an attempt whose issue was relabelled out from under it.

    The label is no longer one refresh drives, so this recovery has no road
    left: nothing here fetches, compares, or publishes for a stage the sync
    does not own. What the attempt left decides what that costs. An issue
    holding a rebase an earlier tick RECORDED, a permission granted for a push
    nobody made, or a branch git has already replayed is not an issue that
    loses nothing by dropping the anchor: the checkout may be standing on a
    rewrite the pull request has never seen, a human's verdict is licensed
    onto a commit no push carried, and the approval debt beside it says a
    publication is still owed.

    Dropped there, the three come apart from one another. The anchor is the
    only thing naming what the branch would go back to, so the replay stops
    being attributable to anything; the permission outlives the attempt it was
    granted for and the next grant trips over it; and a decomposition tick
    reading an issue with no attempt in flight is free to put another agent on
    a change a human already ruled on.

    So nothing is reset and nothing is cleared. The reset cannot run here for
    the same reason the classification cannot: this tick does not know whether
    the hand that moved the label also moved the checkout, and a hard reset
    onto the anchor would answer that by discarding it.

    Which is also why the park has to be taken ONCE. Keeping the record is
    what brings this route back, and this route is reached from the label
    check ahead of every gate -- so every poll under the wrong label arrives
    here again, over a comment nothing has changed. Said again each time, the
    thread fills with one sentence repeated and each park ratchets
    `last_action_comment_id` past whatever the operator wrote: the reply that
    would release the attempt ends up behind the orchestrator's own newest
    comment and the retry scan never sees it.

    What it asks a human for turns on who holds the label (`_stranded_notice`):
    the label back and a reply, or -- beside a live adjudication, which keeps
    its label -- the record reconciled by hand. The record it keeps is what
    that reply brings back, so the recovery context is asked first whether the
    park may go on (`persistence._proves_before_the_park`), each time the park
    is about to be taken.
    """
    if _already_stranded(context.state) or not persistence._proves_before_the_park(context):
        return True
    log.warning(
        "issue=#%d auto-rebase recovery: label %r is not one the refresh "
        "drives and the attempt left records a clear would strand; keeping "
        "them and parking awaiting human",
        context.issue.number, context.label,
    )
    persistence._park_auto_rebase_failure(
        context.gh,
        context.issue,
        context.state,
        message=_stranded_notice(context),
        reason=_REASON_AUTO_BASE_REBASE_FAILED,
    )
    return True


def _park_termless_recovery(context: _AutoRebaseRecoveryContext) -> bool:
    """Hold an anchor standing with none of the terms its attempt records beside it.

    Every attempt this build makes writes the pull request it publishes onto
    and the stage it was entered from in the anchor's own write
    (`startup._record_auto_rebase_attempt`), so an anchor with neither is an
    incomplete transaction: nothing on the comment says which publication the
    branch in front of this tick belongs to. A lease and a measurement say
    where a push may land and how big it is, never whose it is, so no road
    may decide that for it -- not a retry, a landing's finish, a reset, or the
    clear of an attempt that looks unstarted.

    So nothing is pushed, reset, cleared, or finished, and the park is taken
    once, as the stranded one is (`_already_stranded`), with the record kept
    for the human it asks to inspect the branch and clear it. Asked first
    whether the park may go on (`persistence._proves_before_the_park`).
    """
    if _already_stranded(context.state) or not persistence._proves_before_the_park(context):
        return True
    log.warning(
        "issue=#%d auto-rebase recovery: the anchor carries none of the terms "
        "an attempt records beside it; keeping every record and parking "
        "awaiting human rather than publishing for a pull request nothing names",
        context.issue.number,
    )
    persistence._park_auto_rebase_failure(
        context.gh,
        context.issue,
        context.state,
        message=(
            f"{config.HITL_MENTIONS} crash recovery for this issue's auto "
            "rebase: the pinned comment carries the attempt's anchor "
            "(`pending_auto_base_rebase_push_sha`) and none of the terms every "
            "attempt records beside it -- the pull request and the stage it "
            "was made for -- so nothing says which publication the branch "
            "belongs to. Nothing was pushed, reset, or cleared. Inspect the "
            "branch, then clear the `pending_auto_base_rebase_*` fields and "
            "this park's `awaiting_human` and `park_reason` on the pinned "
            "comment; the next tick then rebases afresh."
        ),
        reason=_REASON_AUTO_BASE_REBASE_FAILED,
    )
    return True
