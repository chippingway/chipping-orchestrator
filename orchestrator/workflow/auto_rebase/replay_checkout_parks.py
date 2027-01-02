# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Ask for the rollback onto the anchor when a replay's checkout or remote contradicts its record.

When it resets and parks is `git/base_sync/persistence._reset_clear_and_park`'s to say.
The road that reaches these is in `docs/state-machine.md#base-refresh` ("Base refresh").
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


def _park_rolled_back_recovery(
    context: _AutoRebaseRecoveryContext,
    recovery_snapshot: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Ask for the guarded rollback when the remote was rolled back off this replay.

    The record says the pull request carried the commit on this checkout, and the
    remote is not standing on it now. A retry could overwrite that rollback
    (`_park_announced_recovery`), so a human says which of the two heads the
    branch is supposed to be on.
    """
    local_short = _recovery_notices._short(recovery_snapshot.head)
    remote_short = _recovery_notices._short(recovery_snapshot.remote_head)
    log.warning(
        "issue=#%d auto-rebase recovery: the pinned comment records %s as "
        "published and PR #%d stands on %s; treating the branch as rolled "
        "back out of band rather than force-pushing over it",
        context.issue.number, local_short, context.pr_number, remote_short,
    )
    persistence._reset_clear_and_park(
        context,
        context.pending_pre_rebase_sha,
        message=(
            f"{config.HITL_MENTIONS} crash recovery for PR "
            f"#{context.pr_number}: this issue's pinned comment records "
            f"`{local_short}` as already pushed, and the pull request is "
            f"standing on `{remote_short}` instead -- the branch was rolled "
            "back or moved out of band while the orchestrator was down. "
            "Reissuing the interrupted push would be leased against the very "
            "head it was rolled back to and would overwrite it, so nothing "
            "was pushed. "
            "Investigate the remote branch and reply on this issue with "
            "anything once it is reconciled."
        ),
        reason=_REASON_AUTO_BASE_REBASE_PUSH_FAILED,
    )
    return True


def _park_unrecorded_recovery(
    context: _AutoRebaseRecoveryContext,
    recovery_snapshot: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Ask for the guarded rollback when the attempt's record is in pieces, or does not name the checkout."""
    local_short = _recovery_notices._short(recovery_snapshot.head)
    log.warning(
        "issue=#%d auto-rebase recovery: the record of what this attempt "
        "produced does not vouch for the checkout; resetting %s onto the "
        "anchor rather than publishing a head nothing names",
        context.issue.number, local_short,
    )
    persistence._reset_clear_and_park(
        context,
        context.pending_pre_rebase_sha,
        message=(
            f"{config.HITL_MENTIONS} crash recovery for PR "
            f"#{context.pr_number}: the pinned comment claims a record of the "
            "rebase an earlier tick was interrupted in the middle of, and it "
            f"does not say that `{local_short}` on the branch is that "
            "attempt's own work -- the record is in pieces, or it names some "
            "other commit. Nothing was pushed. Repair or clear "
            "the `pending_auto_base_rebase_*` fields on the pinned comment, "
            "then reply on this issue with anything to retry."
        ),
        reason=_REASON_AUTO_BASE_REBASE_FAILED,
    )
    return True


def _park_undone_recovery(
    context: _AutoRebaseRecoveryContext,
    recovery_snapshot: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Ask for the guarded rollback that finishes the one which put the branch back.

    HEAD is exactly the head the attempt anchored, and the comment carries more than
    an attempt that got no further leaves (`replay_cleanup._unstarted_attempt`). As a
    rule something put the branch back -- a reset whose own park write was lost, or a
    hand at the checkout -- and left behind the bookkeeping that reset owed.

    So the reset is re-run onto the commit the branch is already on, since the
    drop of that bookkeeping follows a reset that landed.

    The park is what the missing half of that rollback owes a human: nothing
    here can say why the branch went back, and guessing would either rebase
    over an operator mid-repair or leave a record nobody reconciles.
    """
    unmoved = _recovery_notices._short(recovery_snapshot.head)
    log.warning(
        "issue=#%d auto-rebase recovery: HEAD is back on the anchor %s and "
        "the comment still carries what the attempt did past it; finishing "
        "the rollback's bookkeeping and parking rather than starting over",
        context.issue.number, unmoved,
    )
    persistence._reset_clear_and_park(
        context,
        context.pending_pre_rebase_sha,
        message=(
            f"{config.HITL_MENTIONS} crash recovery for PR "
            f"#{context.pr_number}: the branch is back on the pre-rebase SHA "
            f"`{unmoved}` and this issue still records the rebase an earlier "
            "tick made past it -- the replay it produced, the announcement a "
            "finish left, or the permission granted for a push nobody made. "
            "Something undid that rebase without finishing its bookkeeping, "
            "and nothing was rebased or pushed. Check the worktree and reply on this issue "
            "with anything once it is where you want it."
        ),
        reason=_REASON_AUTO_BASE_REBASE_FAILED,
    )
    return True


def _park_announced_recovery(
    context: _AutoRebaseRecoveryContext,
    recovery_snapshot: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Ask for the guarded rollback when a finish announced a publication and the remote is off the checkout.

    Somebody moved the pull request or the checkout off the publication, or the
    checkpoint itself is one something took apart. A retry could overwrite a
    rollback under a lease the anchor satisfies: a remote put back on the
    anchor is the very head the push is leased against.
    """
    local_short = _recovery_notices._short(recovery_snapshot.head)
    remote_short = _recovery_notices._short(recovery_snapshot.remote_head)
    log.warning(
        "issue=#%d auto-rebase recovery: a finish on this attempt already "
        "announced a publication and PR #%d is standing on %s rather than on "
        "%s; resetting onto the anchor rather than pushing and announcing a "
        "second time",
        context.issue.number, context.pr_number, remote_short, local_short,
    )
    persistence._reset_clear_and_park(
        context,
        context.pending_pre_rebase_sha,
        message=(
            f"{config.HITL_MENTIONS} crash recovery for PR "
            f"#{context.pr_number}: this issue's pinned comment records that "
            "a finish had already announced this rebase -- the notice went "
            "onto the pull request and the audit event was filed -- and the "
            f"pull request is standing on `{remote_short}` rather than on the "
            f"`{local_short}` on this branch. The publication was rolled back "
            "out of band, or the checkpoint itself was damaged. Reissuing the "
            "push would overwrite that rollback and announce the same rebase "
            "twice, so nothing was pushed. Investigate the remote branch and the "
            "`pending_auto_base_rebase_announced_sha` field, then reply on "
            "this issue with anything to retry."
        ),
        reason=_REASON_AUTO_BASE_REBASE_PUSH_FAILED,
    )
    return True
