# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a landed publication does with the permission that licensed it.

The far end of the transfer: the move of a verdict onto the rewrite a push
just landed, staged into the receipt's own write. On a push, a permission is
spent only where this tick's permit vouched for it, dropped where the
publication went past it, and left standing otherwise; a pull request that
closed on the rewrite settles it on the record's own binding instead
(`_settles_a_merged_transfer`). What is said about the move is
`late_transfer_telemetry`'s. The protocol is on
`docs/state-machine.md#pinned-state` ("Exemption identity and rotation").
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from orchestrator.workflow.late_split import (
    rewrite_reading as _rewrite_reading,
    rewrite_values as _rewrite_values,
    rewrites as _rewrites,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_publication as _publication_gate,
)

log = logging.getLogger("orchestrator.workflow")


@dataclass(frozen=True)
class _Rotation:
    """What the settlement staged for one publication that landed.

    `staged` is what the caller's write turns on: a rotation and a dropped
    permission both change the comment, and a tick that staged neither may not
    spend a request saying what the comment already says.

    `rewrite` is what the caller REPORTS, and it is present only where a
    verdict actually moved. A dropped permission moved nothing -- the
    exemption is where the adjudication put it and always was -- so there is
    no transfer to describe and the stream stays quiet about it.

    `proof` travels with the rewrite because it is the half of the record no
    later reader could recover: which of the two publications proved the move
    is a fact about the remote at the moment of the push, and the receipt
    behind it looks identical either way.
    """

    staged: bool = False
    rewrite: _rewrite_values.LateRewrite | None = None
    proof: _rewrite_values.LateRewriteProof | None = None

    @property
    def is_reportable(self) -> bool:
        """Whether a verdict moved and therefore owes the sinks a record."""
        return self.rewrite is not None


# What a publication with no permission behind it stages and reports.
_NOTHING = _Rotation()


def _rotates_the_exemption(
    gate: _late_gate_models._Gate,
    published: _publication_gate._PublishedCandidate,
) -> _Rotation:
    """Stage what a landed push does to the permission that licensed it.

    Asked of the PERMISSION rather than of the commit, for the reason every
    other reader of this record is: the grant writes the permission and the
    debt in one write for one commit, so a hand-edited target would otherwise
    make the permit invisible and leave a verdict standing over a rewrite
    nothing revalidated.

    Four answers, and only the first of them moves anything. A permission
    naming the commit that just landed, where THIS tick's permit proved out
    for that same commit, is spent: the exemption, its identity, and the phase
    go over together. A permission naming some OTHER commit is one this
    publication has gone past, and it is dropped. A permission no permit
    vouched for on this tick is left exactly where it stands. And a comment
    with no permission on it, one this build cannot read back whole, and one
    already spent each stage nothing at all -- the first has nothing to
    settle, and the other two are records this owner may not repair under the
    authority of a push it is in the middle of receipting.

    Staged rather than persisted, because what makes it durable is the
    receipt's own write: the move and the account of what the remote holds
    land together or not at all.
    """
    authorization = _rewrite_reading.read_rewrite_authorization(gate.state)
    if authorization is None:
        return _NOTHING
    if authorization.phase != _rewrite_values.LateRewritePhase.AUTHORIZED:
        return _NOTHING
    rewrite = authorization.rewrite
    if rewrite.to_sha != published.revision:
        return _abandoned(gate, rewrite, published.revision)
    if published.permitted_sha != rewrite.to_sha:
        return _unvouched(gate, rewrite)
    return _carried(gate, published)


def _unvouched(
    gate: _late_gate_models._Gate, rewrite: _rewrite_values.LateRewrite,
) -> _Rotation:
    """Leave a permission this tick's permit did not vouch for standing.

    Left standing rather than dropped, because a refusal is not evidence the
    transfer is dead: the remote is now on the rewritten commit, which is a
    head the permit accounts for while the permission is outstanding, so a
    later tick whose refusal has cleared can re-ask it in full and settle it
    then. What the standing permission costs in the meantime is a reading --
    the gate defers every approval on this issue back to the permit -- which
    is the conservative half of the same rule.
    """
    log.info(
        "issue=#%d published %s and no permit vouched for it on this tick; "
        "leaving the permission granted for it exactly as it stands rather "
        "than carrying the exemption for %s onto a rewrite nothing "
        "revalidated",
        gate.issue.number, rewrite.to_sha, rewrite.from_sha,
    )
    return _NOTHING


def _carried(
    gate: _late_gate_models._Gate,
    published: _publication_gate._PublishedCandidate,
) -> _Rotation:
    """Carry the exemption onto the commit this push put on the remote.

    The record owner makes the move, not this one: the exemption, the identity
    it carries, and the phase that says the transfer is over are one record,
    and an owner setting the phase for itself would be free to announce a
    transfer whose verdict it never moved. What is decided here is only WHEN
    -- which is now, because the push has landed and the commit is one the
    pull request really carries.
    """
    proof = _proved_by(published)
    rewrite = _rewrites.record_rewrite_publication(gate.state, proof)
    log.info(
        "issue=#%d carried the exemption for %s onto %s, which pull request "
        "#%d %s; the %s rewrite is settled",
        gate.issue.number, rewrite.from_sha, rewrite.to_sha,
        rewrite.pr_number, proof, rewrite.kind,
    )
    return _Rotation(staged=True, rewrite=rewrite, proof=proof)


def _settles_a_merged_transfer(
    gate: _late_gate_models._Gate, published: str, lease: str, pr_number: int,
) -> _Rotation:
    """Spend a permission whose rewrite a pull request shipped when it closed.

    Asked of the record's own binding rather than a permit; nothing where it
    fails, which is the ordinary terminal pull
    request: the caller drops the permission on the rollback's own rule.
    """
    authorization = _rewrite_reading.read_rewrite_authorization(gate.state)
    if authorization is None:
        return _NOTHING
    if authorization.phase != _rewrite_values.LateRewritePhase.AUTHORIZED:
        return _NOTHING
    rewrite = authorization.rewrite
    if (rewrite.to_sha, rewrite.lease, rewrite.pr_number) != (published, lease, pr_number):
        return _NOTHING
    log.info(
        "issue=#%d closed pull request #%d shipped %s, which this issue's "
        "outstanding permission was granted for; settling the transfer its own "
        "receipt never got to",
        gate.issue.number, pr_number, published,
    )
    return _carried(gate, _publication_gate._PublishedCandidate(
        held=False, revision=published, standing=published,
    ))


def _proved_by(
    published: _publication_gate._PublishedCandidate,
) -> _rewrite_values.LateRewriteProof:
    """Which reading proved this publication is the one the permit licensed.

    The head the entry FROZE is the whole of the answer, and it is a reading
    of the remote taken this tick before any effect. Standing on the commit
    already, the push was the leased no-op a lost receipt earns and the work
    reached the remote on a tick that died; standing anywhere else it was the
    head the permit was granted against, and the leased force-push moved it.

    Nothing here reads a record to decide it, because a local note is exactly
    what cannot distinguish the two: the receipt this write is about to make
    looks identical whichever of them happened.
    """
    if published.standing == published.revision:
        return _rewrite_values.LateRewriteProof.ALREADY_PUBLISHED
    return _rewrite_values.LateRewriteProof.PUSHED


def _abandoned(
    gate: _late_gate_models._Gate, rewrite: _rewrite_values.LateRewrite, published: str,
) -> _Rotation:
    """Drop a permission the commit this push published has gone past.

    The permit was granted against one head of one pull request, and this push
    has moved that pull request onto some other commit -- so the remote will
    never again stand where the permit accounts for and no later tick can be
    granted it. What is left is a claim about a push that will never happen,
    which the next rewrite on this issue would have to decide whether to
    replace and which every reader would go on deferring to.

    The exemption needs no repair, and that is what makes the drop safe: the
    grant never moved it, so it is still the commit a human ruled on and the
    identity beside it still describes that commit's own contribution.

    Only an outstanding record this reader can vouch for entirely is dropped
    -- the two refusals above this call are what guarantee it -- which is the
    rollback's rule for the same reason: a group nobody can check is the only
    account there is of how the exemption came to name what it names.
    """
    log.info(
        "issue=#%d published %s and no longer has a head to spend the "
        "permission granted for %s against; dropping it rather than leaving a "
        "claim about a push that cannot happen",
        gate.issue.number, published, rewrite.to_sha,
    )
    _rewrites.clear_rewrite_authorization(gate.state)
    return _Rotation(staged=True)
