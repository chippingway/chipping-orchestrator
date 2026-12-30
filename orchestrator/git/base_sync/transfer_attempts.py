# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Match a rewrite authorization to the exact interrupted rebase attempt.

The lease, pending publication, and adjudicated fingerprint must agree.
Settled permissions name the rewritten pair, while outstanding ones still
name the pair from which the exemption would move. The handoffs this decides
between are in `docs/state-machine.md#pinned-state` ("Late generation state").
"""
from __future__ import annotations

from orchestrator.git.base_sync import transfer_values as _transfer_values


def _made_by_this_attempt(context, authorization, local_head) -> bool:
    """Whether every term of this permission belongs to the attempt in hand.

    `transfers._standing_permission` proves the group is WHOLE and that its rewritten end is
    the commit on this checkout. Whole is not the same as this attempt's: each
    field is individually well-shaped, and a comment where the publication,
    the leased head, or the digest came from somewhere else reads back exactly
    as cleanly as one that did not. So the lease is held to the anchor, the
    publication to the attempt's own record, and the digest and the pair to the
    issue's own.
    """
    rewrite = authorization.rewrite
    if rewrite.lease != context.pending_pre_rebase_sha:
        return False
    if not _agrees_with_the_attempt(
        context.pending_rewrite, rewrite, local_head,
    ):
        return False
    return _names_the_adjudicated_pair(context, authorization)


def _agrees_with_the_attempt(recorded, rewrite, local_head) -> bool:
    """Whether the attempt's own record and this permission say one thing.

    Three disagreements refuse. A record naming a head that is not the one in
    hand disowns the checkout the permission claims
    (`models._PendingRewrite.names`). Terms that are not the permission's own, with a head
    beside them or none, scope it to a push nobody made here. And a record in
    pieces can say neither, which is not the same as saying nothing.

    No record at all is refused too. Why an anchor standing with none beside it
    names no publication is in `docs/state-machine.md#pinned-state` ("Pinned
    state").
    """
    if not recorded.is_declared:
        return False
    if recorded.sha and not recorded.names(local_head):
        return False
    return (rewrite.pr_number, rewrite.source_stage) == (
        recorded.pr_number, recorded.stage,
    )


def _names_the_adjudicated_pair(context, authorization) -> bool:
    """Whether the digest and the pair this record carries are the issue's.

    The end the phase binds is the one the semantic identity has to name --
    the accepted commit and the base it was measured over while the transfer
    stands, the rewritten commit and the base it was replayed onto once the
    receipt has moved it. A pair or a digest from another reading is not the
    one the exemption stands on, however well each
    field is shaped on its own.
    """
    from orchestrator.workflow.late_split import (
        exemption_reading as _exemption_reading,
    )
    identity = _exemption_reading.read_semantic_identity(context.state)
    if identity is None or identity.fingerprint != authorization.fingerprint:
        return False
    rewrite = authorization.rewrite
    named = (
        (rewrite.to_sha, rewrite.to_base_sha) if _transfer_values._is_settled(authorization)
        else (rewrite.from_sha, rewrite.from_base_sha)
    )
    return (identity.candidate_sha, identity.base_sha) == named
