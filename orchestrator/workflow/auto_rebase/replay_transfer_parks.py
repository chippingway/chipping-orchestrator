# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Refuse a recovered replay nothing licenses, or a landed head whose route cannot be finished.

For an unlicensed replay the rollback onto the anchor is asked for, on the
conditions `git/base_sync/persistence._reset_clear_and_park` gives. A head the
pull request already carries keeps its checkout and its attempt for
reconciliation. The recovery that ends in either is in
`docs/state-machine.md#base-refresh` ("Base refresh").
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.git.base_sync import persistence
from orchestrator.git.base_sync.models import (
    _AutoRebaseRecoveryContext,
    _AutoRebaseRecoverySnapshot,
)
from orchestrator.git.base_sync.state import (
    _REASON_AUTO_BASE_REBASE_FAILED,
    _REASON_AUTO_BASE_REBASE_PUSH_FAILED,
)
from orchestrator.workflow.auto_rebase import recovery_notices as _recovery_notices

log = logging.getLogger("orchestrator.base_sync")


def _park_unfinished_recovery(
    context: _AutoRebaseRecoveryContext,
    recovery_snapshot: _AutoRebaseRecoverySnapshot,
    detail: str,
) -> bool:
    """Ask to park, without a reset, a landed head this tick may not finish.

    This tick read the pull request on the checkout's head, or pushed that head
    itself, and may not finish the route behind it. `detail` is the reason, and it
    is the operator's whole starting point: that nothing shows this attempt
    published the head is one of them (`git/base_sync/landed_recovery._unfinishable`).

    HEAD is deliberately left alone. Every other park here asks for a reset onto
    the pre-rebase anchor; here a reset could take the checkout off work the pull
    request has and hand the next reader a branch behind it.

    The attempt stays pinned with it, and whether the park may go on is asked
    first, for the reason `git/base_sync/persistence._proves_before_the_park` gives.
    """
    if not persistence._proves_before_the_park(context):
        return True
    local_short = _recovery_notices._short(recovery_snapshot.head)
    log.warning(
        "issue=#%d auto-rebase recovery: PR #%d carries %s and this tick "
        "cannot finish the route behind it (%s); leaving HEAD and the "
        "recovery anchor exactly as they are and parking awaiting human",
        context.issue.number, context.pr_number, local_short, detail,
    )
    persistence._park_auto_rebase_failure(
        context.gh,
        context.issue,
        context.state,
        message=(
            f"{config.HITL_MENTIONS} crash recovery for PR "
            f"#{context.pr_number}: the rebased branch reached the remote, so "
            f"PR #{context.pr_number} carries `{local_short}` -- but the "
            f"route behind that push cannot be finished safely because "
            f"{detail}. HEAD has NOT been reset: the worktree is standing on "
            "the commit the PR carries. Investigate the pinned comment and "
            "the remote branch, then reply on this issue with anything once "
            "they are reconciled."
        ),
        reason=_REASON_AUTO_BASE_REBASE_PUSH_FAILED,
    )
    return True


def _park_unvouched_recovery(
    context: _AutoRebaseRecoveryContext,
    recovery_snapshot: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Ask for the guarded rollback rather than publish past a claim nobody can vouch for.

    The comment claims an exemption, a transfer, or a debt nobody can tie to this
    attempt (`git/base_sync/transfers._carried_by`), and the checkout is standing
    on a head the remote is not on.

    The road behind this refusal could reach the ordinary cumulative gate, whose
    reading is no answer for an adjudicated change
    (`transfer_permits._permits_the_publication`) and whose own write would
    replace a debt somebody else is owed
    (`git/base_sync/transfer_publication._foreign_debt`).
    """
    local_short = _recovery_notices._short(recovery_snapshot.head)
    log.warning(
        "issue=#%d auto-rebase recovery: the pinned comment claims an "
        "exemption, a transfer, or a debt this build cannot tie to this "
        "attempt; resetting %s onto the anchor and parking rather than "
        "measuring or pushing on a record nothing checked",
        context.issue.number, local_short,
    )
    persistence._reset_clear_and_park(
        context,
        context.pending_pre_rebase_sha,
        message=(
            f"{config.HITL_MENTIONS} crash recovery for PR "
            f"#{context.pr_number}: this issue's pinned comment claims an "
            "adjudication exemption, a transfer of one, or a publication debt "
            "that the orchestrator cannot tie to this rebase, and the "
            f"interrupted rebase left `{local_short}` on the branch. Publishing "
            "it would act on a record nothing could check -- sending a change "
            "a human already ruled on back into adjudication, or overwriting "
            "a push somebody else is still owed -- so nothing was pushed. "
            "Repair the `late_exempt_*` / `late_rewrite_*` / `late_approved_*` "
            "fields on the pinned comment, then reply on this issue with "
            "anything to retry."
        ),
        reason=_REASON_AUTO_BASE_REBASE_FAILED,
    )
    return True


def _park_refused_permit_recovery(
    context: _AutoRebaseRecoveryContext,
    recovery_snapshot: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Ask for the guarded rollback when the permit for an unpushed replay refuses.

    Why it is not measured instead is `transfer_permits._permits_the_publication`'s.
    """
    local_short = _recovery_notices._short(recovery_snapshot.head)
    log.warning(
        "issue=#%d auto-rebase recovery: no permit licenses %s to publish and "
        "there is nothing else this road may publish it on; resetting onto "
        "the anchor rather than measuring an adjudicated change again",
        context.issue.number, local_short,
    )
    persistence._reset_clear_and_park(
        context,
        context.pending_pre_rebase_sha,
        message=(
            f"{config.HITL_MENTIONS} crash recovery for PR "
            f"#{context.pr_number}: an earlier tick rebased this branch onto "
            "the advanced base and died before pushing, and the permission "
            f"that would let `{local_short}` publish as the change a human "
            "already adjudicated no longer holds -- the pull request, the "
            "stage, the checkout, the leased head, or the two contributions "
            "no longer agree, and the orchestrator log names which. "
            "Publishing it on anything else would send that change back into "
            "adjudication, so nothing was pushed. Reconcile the pinned comment and reply "
            "on this issue with anything to retry."
        ),
        reason=_REASON_AUTO_BASE_REBASE_FAILED,
    )
    return True


def _park_unproven_replay_recovery(
    context: _AutoRebaseRecoveryContext,
    recovery_snapshot: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Ask for the guarded rollback where nothing can vouch for a replay in flight.

    The attempt died between `git rebase` and the write that names what it
    produced, and the evidence a permit would prove the replay by will not
    assemble (`transfer_evidence._reconstructed`). There is nothing left to
    prove the head by, and the road behind this one is the ordinary cumulative
    reading, which answers a different question: a count says how big a change
    is, never whose it is.
    """
    local_short = _recovery_notices._short(recovery_snapshot.head)
    log.warning(
        "issue=#%d auto-rebase recovery: the attempt died before recording "
        "the replay it made and nothing on this issue can vouch for %s; "
        "resetting onto the anchor rather than publishing a head no record "
        "and no verdict names",
        context.issue.number, local_short,
    )
    persistence._reset_clear_and_park(
        context,
        context.pending_pre_rebase_sha,
        message=(
            f"{config.HITL_MENTIONS} crash recovery for PR "
            f"#{context.pr_number}: an earlier tick rebased this branch and "
            "died before it could record which commit that produced, so "
            f"nothing on this issue vouches for `{local_short}` -- and this "
            "issue carries no adjudication verdict the contribution could be "
            "proved against instead. Publishing it would force-push a head "
            "no record names over the pull request, so nothing was pushed. "
            "Check the worktree and reply on this issue with anything to "
            "have the rebase made again."
        ),
        reason=_REASON_AUTO_BASE_REBASE_FAILED,
    )
    return True
