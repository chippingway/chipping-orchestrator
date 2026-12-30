# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Reconstruct a clean rebase's contribution and declared publication evidence.

A frozen base and whole semantic identity name both ends of the rewrite.
Nothing is decided here: what a permit is granted on is in
`docs/state-machine.md#pinned-state` ("Exemption identity and rotation").
"""
from __future__ import annotations

from orchestrator.git.base_sync import transfer_values as _transfer_values
from orchestrator.git.base_sync.models import (
    _AutoRebaseContext,
    _AutoRebaseRecoveryContext,
    _PendingRewrite,
)
from orchestrator.git.base_sync.state import log
from orchestrator.git.measurement import commits as measurement_commits


def _rewritten_by_the_rebase(
    context: _AutoRebaseContext | _AutoRebaseRecoveryContext,
    before_sha: str,
    after_sha: str,
    publication: _PendingRewrite | None = None,
):
    """What this rebase replaced, as the evidence a transfer is granted on, or None.

    The pair the contribution came FROM is the one the exemption's semantic identity
    names, and the pair it went TO is the head the replay left and the base the
    remote says its branch is at. None where either cannot be shown: a comment with
    no whole semantic identity, or a base the remote would not name or this host
    does not hold even after a fetch.

    Why the base is what the REMOTE says rather than the local ref the rebase
    named is in
    `docs/security.md#what-a-trusted-pinned-record-still-cannot-license`.

    `publication` is the terms a recovery's attempt recorded, since the issue may
    have been relabelled or repointed after the crash. None takes the context's own.

    The pre-rebase anchor goes down as the LEASE rather than as the commit
    the contribution came from, and the two are deliberately kept apart. It is the
    head the force-push behind this is pinned to, and not always the commit the
    exemption names (`late_transfer._put_back`).
    """
    from orchestrator.workflow.late_split import (
        exemption_reading as _exemption_reading,
        rewrite_values as _rewrite_values,
    )
    identity = _exemption_reading.read_semantic_identity(context.state)
    if identity is None:
        return None
    replayed_onto = measurement_commits._freeze_base_commit(
        context.spec, context.worktree,
    )
    if not replayed_onto.is_frozen:
        return None
    made_against = publication or _PendingRewrite(
        sha=after_sha, pr_number=context.pr_number, stage=context.label,
    )
    return _rewrite_values.LateRewrite(
        kind=_rewrite_values.LateRewriteKind.AUTO_CLEAN_REBASE,
        from_sha=identity.candidate_sha,
        from_base_sha=identity.base_sha,
        to_sha=after_sha,
        to_base_sha=replayed_onto.sha,
        pr_number=made_against.pr_number,
        source_stage=made_against.stage,
        lease=before_sha,
    )


def _reconstructed(
    context: _AutoRebaseRecoveryContext,
    local_head: str,
    carried: _transfer_values._Handoff,
):
    """The evidence a recovery asks the permit over where the grant never landed, or None.

    Assembled over the pull request and stage the interrupted tick recorded.

    Nothing at all is assembled where `_vouches_for_the_checkout` refuses the
    record: evidence made up to fill that gap is the one thing this owner may
    not offer the permit.

    None for every handoff but `UNRECORDED`, each for its own reason: one still
    outstanding IS the evidence and is re-asked over the terms the grant was
    taken on, a spent one describes a transfer that is over, one nobody can
    vouch for may not be replaced by a claim this owner made up, and an issue
    carrying no verdict has nothing to carry.
    """
    if carried != _transfer_values._Handoff.UNRECORDED:
        return None
    if not _vouches_for_the_checkout(context.pending_rewrite, local_head):
        return None
    rewrite = _rewritten_by_the_rebase(
        context, context.pending_pre_rebase_sha, local_head,
        publication=context.pending_rewrite,
    )
    if rewrite is not None:
        log.info(
            "issue=#%d auto-rebase recovery: the interrupted tick left %s on "
            "the branch and no permission for it; re-deriving what the replay "
            "of %s contributes so the gate rules on the transfer it would have",
            context.issue.number, local_head[:8], rewrite.from_sha[:8],
        )
    return rewrite


def _vouches_for_the_checkout(
    recorded: _PendingRewrite, local_head: str,
) -> bool:
    """Whether this record may be the terms the head in hand is decided on.

    A record naming this exact commit may, and so may one carrying the terms and no
    head: the head in hand is then offered to the permit to be proved by what it
    contributes, and nothing here asserts the checkout is the replay.

    Nothing else may: a record naming another commit disowns the checkout
    (`models._PendingRewrite.names`), and one whose terms cannot be read cannot say
    which publication anything was for.
    """
    if recorded.sha:
        return recorded.names(local_head)
    return recorded.is_declared
