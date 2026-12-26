# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Grant or refuse an exemption transfer and persist its permission with publication debt.

Evidence, publication, checkout, owner, base, and authorization checks run
in their fixed order before contribution proof. A write that raises an
ordinary exception restores the in-memory state it started from and refuses
the permit (`RecordRefused` propagates); a proved rollback abandons only its
outstanding permission.
The terms and the two phases are on `docs/state-machine.md#pinned-state`
("Exemption identity and rotation").
"""
from __future__ import annotations

import logging

from orchestrator.github import pinned_refusal as _pinned_refusal
from orchestrator.workflow.late_split import (
    exemption_reading as _exemption_reading,
    rewrite_reading as _rewrite_reading,
    rewrite_values as _rewrite_values,
    rewrites as _rewrites,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_transfer_checkout as _late_transfer_checkout,
    late_transfer_contribution as _late_transfer_contribution,
    late_transfer_evidence as _late_transfer_evidence,
    late_transfer_reading as _late_transfer_reading,
    late_verdict_debt as _late_verdict_debt,
)

log = logging.getLogger("orchestrator.workflow")

# What the gate reports a carried-over candidate as, spelled the way the log
# line it joins reads.
_CARRIED_OVER = "carries an adjudicated change through a workflow rewrite"


def _carried_over(gate: _late_gate_models._Gate, candidate_sha: str) -> str:
    """Grant this rewritten commit a transfer permit, or "" where it may not.

    A grant records the permission and the publication debt it licenses; the
    exemption itself stays on the accepted commit until the receipt of that
    push rotates it (`late_rotation`).

    Answered before anything is measured and before anything is pushed, and
    answered in silence for every candidate that is not a rewrite of an
    accepted one: a squash of work nobody adjudicated is the ordinary case,
    and a line about it on every approval would say nothing.

    Past that, a refusal IS worth a line: a change a human already ruled on
    will not publish on that ruling, so the reason is said out loud even
    though nothing is parked over it.
    """
    rewrite = gate.rewrite or _late_transfer_reading._outstanding_rewrite(gate.state, candidate_sha)
    if rewrite is None or rewrite.to_sha != candidate_sha:
        return ""
    identity = _exemption_reading.read_semantic_identity(gate.state)
    if identity is None or identity.exempt_sha != rewrite.from_sha:
        return ""
    permit = _permit(gate, rewrite, identity)
    if not permit.is_granted:
        log.info(
            "issue=#%d may not carry the exemption for %s onto the rewritten "
            "%s (%s); measuring it as a fresh candidate",
            gate.issue.number, rewrite.from_sha, rewrite.to_sha,
            permit.refusal,
        )
        return ""
    granted = _authorized(
        gate, rewrite, permit.fingerprint, identity.fingerprint,
    )
    return _CARRIED_OVER if granted else ""


def _permit(
    gate: _late_gate_models._Gate,
    rewrite: _rewrite_values.LateRewrite,
    identity: _exemption_reading.LateSemanticIdentity,
) -> _late_transfer_contribution._Permit:
    """Everything a transfer is granted on, asked in the order it costs.

    The evidence's own shape first, because it costs nothing and no later
    question means anything without it. Then the authorization already on the
    comment, which is the one thing a grant would DESTROY rather than merely
    read. Then the publication, which this call has already read. Then the two
    local git reads -- the checkout, and the lease as an object this host has
    to hold. Then the two requests: the issue, and the branch the rewritten
    contribution claims to be read over, which is the one end no digest can
    prove for itself. And the fingerprints last, because they are the heaviest
    reading in the domain -- every object either contribution names is read
    back in full -- and there is no point taking them for a transfer something
    cheaper has already refused.

    The operator authorization behind the exemption is asked with them rather
    than at the door for that same reason: proving one is a fingerprint, since
    every other term of an authorization is the pinned comment agreeing with
    itself. Its own reading is the first of the three, because a transfer that
    may not happen at all should not pay for the two that compare
    contributions.
    """
    for question in (
        _late_transfer_evidence._unusable_evidence,
        _late_transfer_reading._unreadable_authorization,
        _late_transfer_evidence._disagreeing_publication,
        _late_transfer_checkout._unproven_checkout,
        _late_transfer_checkout._unproven_lease,
        _late_transfer_checkout._unconfirmed_owner,
        _late_transfer_checkout._unproven_base,
        _late_transfer_reading._unauthorized_exemption,
    ):
        refusal = question(gate, rewrite)
        if refusal:
            return _late_transfer_contribution._Permit(refusal=refusal)
    permit = _late_transfer_contribution._equal_contributions(gate, rewrite, identity)
    if permit.refusal:
        return permit
    disagreeing = _late_transfer_reading._disagreeing_authorization(gate, permit.fingerprint)
    return _late_transfer_contribution._Permit(refusal=disagreeing) if disagreeing else permit


def _authorized(
    gate: _late_gate_models._Gate,
    rewrite: _rewrite_values.LateRewrite,
    fingerprint: str,
    recorded: str,
) -> bool:
    """Stage what licenses this rewrite to publish and write it, before any push.

    What licenses THIS tick's publication is the permit itself, handed back to
    the gate -- so nothing has to be rotated early for the push to be allowed.

    The permission and the debt its push is owed are staged together and ride
    one write. The verdict that follows this call finds the debt already
    staged for the same commit and leaves it exactly as it is.

    The answer is `_persisted`'s, which is narrower than durable: False only
    where the write raised an ordinary exception, `RecordRefused` propagating,
    and True where the pinned writer declined the write without raising.
    """
    before = dict(gate.state.state_data)
    log.info(
        "issue=#%d carries the exemption for %s onto %s: the %s rewrite left "
        "the contribution the adjudication accepted (%s) unchanged",
        gate.issue.number, rewrite.from_sha, rewrite.to_sha,
        rewrite.kind, recorded,
    )
    _rewrites.record_rewrite_authorization(gate.state, rewrite, fingerprint)
    _late_verdict_debt._stages_unmeasured_debt(
        gate, rewrite.to_sha, rewrite.lease,
    )
    return _persisted(gate, before)


def _persisted(gate: _late_gate_models._Gate, before: dict) -> bool:
    """Make the staged permission and debt durable, or restore the comment.

    Everything above is staged in memory on the pinned state the whole tick
    shares, so a failed write left as it stands would hand every owner behind
    this one a permission the write never confirmed -- and the first of them
    to write for its own reasons would make it durable.

    So on an ordinary exception the in-memory payload is put back exactly as
    it was found and False refuses the permit; the tick carries on rather than
    ending in an exception the caller could not roll its rewrite back for.
    What the remote holds after an unconfirmed write stays unknown, as for
    every unconfirmed write (contract C-06), and a later tick reads it afresh.
    A record admission refuses (`RecordRefused`) propagates, for the
    dispatcher to answer, with the payload still staged. A write the pinned
    writer declines without raising may leave `synced` as it was, and this
    answers True without checking whether the writer refreshed it.

    Restored by content rather than by re-reading GitHub, because the read
    that would supply one is the request that just failed -- and because what
    this owes is exactly the payload the call started from, which it holds.

    A payload the staging did not change is already durable and spends no
    request: that is what a recovery re-asking the permit over the record the
    grant left arrives at, and a write there would cost a request to say what
    the comment already says.
    """
    if gate.state.state_data == before:
        return True
    try:
        gate.gh.write_pinned_state(gate.issue, gate.state)
    except _pinned_refusal.RecordRefused:
        # A record admission refuses is the dispatcher's to answer, not this catch's.
        raise
    except Exception:
        log.warning(
            "issue=#%d could not record the transfer it granted onto %s; "
            "leaving the exemption where the adjudication put it and "
            "measuring the rewrite as a fresh candidate",
            gate.issue.number, gate.state.get(_exemption_reading.LATE_EXEMPT_SHA),
            exc_info=True,
        )
        gate.state.state_data.clear()
        gate.state.state_data.update(before)
        return False
    return True


def _abandoned_authorization(gate: _late_gate_models._Gate, restored: str) -> bool:
    """Drop the permission a rolled-back rewrite will never spend.

    Left standing it is a claim about this issue's exemption that no later
    write spends and no reader can act on -- and the next rewrite would be
    deciding whether to replace a record describing a push that never
    happened. So it goes with the commit it was about.

    Only an `authorized` record is dropped, and only one this reader can vouch
    for entirely. A `published` one describes a transfer the pull request
    already carries and the exemption has already moved for; a record missing
    or damaged in any field describes a permission nobody can check, and
    dropping it would throw away the only account of how the exemption came to
    name what it names.

    Answers whether it changed anything, so the caller writes the pinned
    comment exactly when there is something in it to make durable.
    """
    authorization = _rewrite_reading.read_rewrite_authorization(gate.state)
    if authorization is None or not _put_back(authorization.rewrite, restored):
        return False
    if authorization.phase != _rewrite_values.LateRewritePhase.AUTHORIZED:
        return False
    _rewrites.clear_rewrite_authorization(gate.state)
    log.info(
        "issue=#%d dropped the permission a refused rewrite held to carry its "
        "exemption onto %s, which its branch was reset off",
        gate.issue.number, authorization.rewrite.to_sha,
    )
    return True


def _put_back(rewrite: _rewrite_values.LateRewrite, restored: str) -> bool:
    """Whether this reset landed where the rewrite found the branch.

    Two ends of the record answer it, because which of them the branch was
    standing on beforehand is a fact about the REWRITE rather than about the
    exemption. A squash collapses the accepted commit itself, so the head it
    replaced is the commit the contribution came from. A refresh-time base
    rebase replays whatever the branch had and reads the pre-rebase anchor for
    itself, so what a reset goes back to there is the head the force-push was
    leased against -- which is the accepted commit only while the branch was
    standing exactly on it, and the equality of the two contributions never
    claimed that it was.

    Held to the record's own ends rather than to "anywhere but the rewritten
    commit", which is the fail-closed rule every other reader of this group
    follows: a reset nothing here can tie to the permission in front of it is
    not this rewrite's rollback, and the group is the only account there is of
    how the exemption came to name what it names.
    """
    return restored in (rewrite.from_sha, rewrite.lease)
