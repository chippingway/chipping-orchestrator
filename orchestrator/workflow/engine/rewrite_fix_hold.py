# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The hold a reviewer-requested fix owing its report puts on an interrupted base rebase.

The base-rewrite coordinator (`base_rewrite`) asks `held_for_fix_report`
before it hands an anchor to the recovery: the rebase is retried only where
the report matches the replay in the checkout, and otherwise the attempt is
kept, with one repair notice for the operator. The recovery itself
(`rewrite_recovery`) asks `holds_the_fetched_replay` of the snapshot it takes
after its fetch, before classifying it, since that snapshot reads HEAD a
second time and the reading can fail, or find the checkout moved, where the
first did not. A checkout whose lag against base did not read is asked
`holds_an_uncompared_replay` instead, since the road behind it aborts with
no comparison at all. The retry (`rewrite_retry`) asks `holds_an_unread_push`
of a publication its transport refused, since that transport reads HEAD a
third time, just before the push, and parks a replay whose report the fix
decision refused through `parks_the_held_fix`, the same repair the
coordinator parks a mismatched anchor for.
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.git.base_sync import recovery as _recovery
from orchestrator.git.base_sync.models import (
    _AutoRebaseContext,
    _AutoRebaseRecoveryContext,
    _AutoRebaseRecoverySnapshot,
)
from orchestrator.git.base_sync.rewrite_handoffs import _LandedRewrite, _RewriteRefusal
from orchestrator.git.base_sync.state import _REASON_AUTO_BASE_REBASE_FAILED
from orchestrator.git.verification import probes
from orchestrator.workflow.engine import repair_parks, report_delivery, rewrite_landing_moved as _landing_moved
from orchestrator.workflow.stages.implementing import late_approval_reading, late_fix_report
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


def held_for_fix_report(context: _AutoRebaseContext) -> bool:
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
    head = None
    if _describes_the_replay(context, replay):
        head = probes._head_sha(context.worktree)
        if head == replay:
            return False
    if head != "":
        parks_the_held_fix(recovery)
    return True


def holds_an_uncompared_replay(context: _AutoRebaseContext) -> bool:
    """Whether a checkout whose lag against base did not read keeps a held fix's replay for the next poll.

    That road takes the recovery's fail-closed abort with no comparison
    (`rewrite_recovery.answers_an_unreadable_checkout`), and its reset puts
    the checkout back on the anchor and takes the anchor down. A HEAD that
    reads as the replay does not make that safe: for a fix whose report
    describes the replay, the reset displaces the very work the report is
    about. So the tick holds, whatever HEAD reads and whatever label the
    issue wears since the attempt recorded its fixing replay, with nothing
    reset, abandoned, parked or announced, and the next poll compares it. Any
    other attempt is asked as `held_for_fix_report` asks it.
    """
    if context.pending_pre_rebase_sha:
        recovery = _recovery._recovery_context(context)
        if _holds_the_reported_replay(recovery):
            log.info(
                "issue=#%d holding replay %.8s: the checkout's lag against base did not read, "
                "and the fix report describes that replay", context.issue.number, recovery.pending_rewrite.sha,
            )
            return True
    return held_for_fix_report(context)


def holds_the_fetched_replay(context: _AutoRebaseRecoveryContext, observed: _AutoRebaseRecoverySnapshot) -> bool:
    """Whether the snapshot the recovery read behind its fetch keeps a held fix's replay.

    The snapshot is the second reading of HEAD, taken after the fetch, so it
    can disagree with the one `held_for_fix_report` took. Classified, an
    empty head reads as a replay nobody recorded and a head off the replay as
    a rollback, and either road resets the checkout onto its anchor; for a
    fix whose report describes the replay that is the very work the report
    is about. So the tick holds before any classification, with nothing
    reset or abandoned. A head that did not read is announced to nobody and
    read again by the next poll; one that moved off the replay is the
    mismatch the coordinator parks for, with the anchor kept and its one
    repair notice posted or recovered -- on `workflow:fixing`, whose stage
    that notice hands the reply to; under another label it is classified as
    before.
    """
    replay = context.pending_rewrite.sha
    if observed.local_head == replay or not _holds_the_reported_replay(context):
        return False
    if observed.local_head and context.label != WorkflowLabel.FIXING:
        return False
    log.info(
        "issue=#%d holding the recovery of replay %.8s: the checkout's HEAD read %r behind the fetch, "
        "and the fix report describes that replay", context.issue.number, replay, observed.local_head,
    )
    if observed.local_head:
        parks_the_held_fix(context)
    return True


def holds_an_unread_push(context: _AutoRebaseRecoveryContext, landing: _LandedRewrite | None) -> bool:
    """Whether a retry whose transport could not read HEAD keeps a held fix's replay for the next poll.

    The transport reads the checkout once more just before the push
    (`rewrite_publication.CandidatePush.reads`), and a HEAD that reading could
    not take sends nothing. Answered as a push that failed, the recovery
    resets the checkout onto its anchor and parks; for a fix whose report
    describes the replay that discards the very work the report is about, on
    no evidence the replay was lost. So the tick holds with nothing reset,
    written, parked or announced, and the next poll reads HEAD again.
    """
    unread = landing is not None and landing.refusal is _RewriteRefusal.UNREADABLE_HEAD
    if not unread or not _holds_the_reported_replay(context):
        return False
    log.info(
        "issue=#%d holding the retry of replay %.8s: the checkout's HEAD did not read before the push, "
        "and the fix report describes that replay", context.issue.number, context.pending_rewrite.sha,
    )
    return True


def _holds_the_reported_replay(context: _AutoRebaseRecoveryContext) -> bool:
    """Whether the recovery is of a fixing replay the fix's pinned report describes, with a report required.

    A fixing replay is one the attempt recorded for `workflow:fixing`
    (`pending_rewrite.stage`) or one whose issue still wears that label, so a
    relabel since the attempt does not turn the work the report describes
    into a checkout a reset may displace.
    """
    fixing = WorkflowLabel.FIXING in {context.label, context.pending_rewrite.stage}
    if not fixing or not late_approval_reading.report_required(context.state):
        return False
    return _describes_the_replay(context, context.pending_rewrite.sha)


def _describes_the_replay(context: _AutoRebaseContext | _AutoRebaseRecoveryContext, replay: str) -> bool:
    """Whether the fix's pinned report describes the replay the attempt recorded."""
    state = context.state
    return late_fix_report.describes_candidate(state, context.spec.slug, state.get("branch"), replay)


def parks_the_held_fix(context: _AutoRebaseRecoveryContext) -> None:
    """Keep the operator's reply pending while this anchor still owns the checkout.

    Asked by the coordinator for an anchor its report does not match, by the
    recovery for a replay moved behind its fetch, and by the retry for a
    replay whose report the fix decision refused -- edited, withdrawn, or no
    longer verifiable -- with the reply that released it unstaged where
    nothing landed (`rewrite_retry`).

    Parked only once the verification a finish of the attempt captured is
    proved or abandoned (`rewrite_landing_moved.abandons_unproved`), and not
    on this poll where that answer wrote the pinned comment: the next poll
    parks over what it wrote.
    """
    decided_on = context.state.synced
    if not _landing_moved.abandons_unproved(context) or context.state.synced != decided_on:
        return
    anchor = f"An interrupted base rebase also owns this checkout (anchor `{context.pending_pre_rebase_sha}`)."
    state = context.state
    state.set(report_delivery.UNREPORTED_WORK, True)
    notice = repair_parks.FixReportRepair(
        _REASON_AUTO_BASE_REBASE_FAILED, context.pending_pre_rebase_sha,
        f"{config.HITL_MENTIONS} the fix for PR #{context.pr_number} is waiting for its developer report. "
        f"{anchor} Check the local branch and PR head against that attempt. Preserve the unpublished fix, "
        "clear the reconciled `pending_auto_base_rebase_*` fields on the pinned issue comment, "
        "and reply here so the developer can finish its report.",
    )
    notice.park(context.gh, context.issue, state)
