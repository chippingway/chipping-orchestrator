# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Keep an interrupted attempt whose publication or workflow label moved, or that names no publication at all.

Neither a reset nor a clear can be justified against another publication, or
against an anchor whose attempt recorded no terms to name one by.
The recovery leaves the checkout where it is and the attempt standing. While a park is
recorded (`_already_stranded`), a stranded or termless one is not taken again, so a
repeated tick consumes no human reply. What
these parks keep, and what the stranded one asks for, is in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import persistence
from orchestrator.workflow.auto_rebase.models import (
    _AutoRebaseContext,
    _AutoRebaseRecoverySnapshot,
)
from orchestrator.workflow.auto_rebase.state import _REASON_AUTO_BASE_REBASE_FAILED
from orchestrator.workflow.stages.decomposition import late_relabel as _late_relabel

log = logging.getLogger("orchestrator.base_sync")


def _park_foreign_publication_recovery(
    context: _AutoRebaseContext,
    recovery_snapshot: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Park, without a reset, an attempt made for another publication.

    The interrupted tick recorded which pull request it rebased for and which
    stage it was entered from, and the issue no longer says the same. A finish
    files its audit event under the stage this tick reads and drops the attempt's
    record, so finishing here could attribute the dead tick's
    work to a publication it was never made for, and drop the one record that
    could ever say otherwise.

    Nothing is reset. Which publication the branch belongs to is exactly what
    this tick cannot say, and putting the checkout back onto the anchor would
    throw the replay away to settle a question about the pull request rather
    than about the commit. The attempt stays pinned with it, and whether the park
    may go on is asked first, for the reason
    `persistence._proves_before_the_park` gives.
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
    """Whether a park on this module's reason is already standing.

    Two fields, read beside an anchor still pinned. They need not be the stranded
    or the termless park's own: the foreign-publication park, and one behind a
    reset git refused, keep the attempt under this reason too.
    """
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    return state.get(_pinned_keys.PARK_REASON) == _REASON_AUTO_BASE_REBASE_FAILED


def _stranded_notice(context: _AutoRebaseContext) -> str:
    """What the stranded park asks a human for, given who holds the label.

    Under a live adjudication the label is the adjudication's, so the notice asks
    for the two records to be reconciled instead of for the label back.
    """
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


def _park_stranded_recovery(context: _AutoRebaseContext) -> bool:
    """Hold an attempt whose issue was relabelled out from under it.

    The label is no longer one refresh drives, so this recovery has no road
    left: nothing here classifies or publishes for a stage the sync does not own.
    Cleared here, what the attempt left comes apart. Its record is what names the
    replay and the head the branch would go back to, so the replay stops being
    attributable to anything; the permission and its debt outlive the attempt
    they were granted for, and with no anchor beside it that debt freezes the
    branch (`frozen._claimed_by`); and a decomposition tick
    reading an issue with no attempt in flight is free to put another agent on
    a change a human already ruled on.

    So nothing is reset and the attempt is kept. What an earlier finish
    captured for it is answered for ahead of the park
    (`persistence._proves_before_the_park`): proved again over a checkout on
    disk, and with the checkout gone abandoned in the park's own write, nothing proved.
    The reset cannot run here for the same reason the classification cannot: this tick does not know whether
    the hand that moved the label also moved the checkout, and a hard reset
    onto the anchor would answer that by discarding it.

    Which is also why the park is not taken again while it is recorded.
    Keeping the attempt is what brings this route back: a later tick under the
    wrong label can reach it again over a comment nothing has changed. Said
    again each time, the
    thread fills with one sentence repeated and each park ratchets
    `last_action_comment_id` past whatever the operator wrote: the reply that
    would release the attempt ends up behind the orchestrator's own newest
    comment and the retry scan never sees it.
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


def _park_termless_recovery(context: _AutoRebaseContext) -> bool:
    """Hold an anchor standing with none of the terms its attempt records beside it.

    Nothing the attempt recorded says which publication it was made for. A
    lease and a measurement say where a push may land and how big it is, never
    whose it is, so no road may decide that for it -- not a retry, a landing's
    finish, a reset, or the clear of an attempt that looks unstarted.

    A recorded park is not taken again, for the reason `_park_stranded_recovery` gives.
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
