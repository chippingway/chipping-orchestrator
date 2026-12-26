# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Rewrite authorization claims, whole-record reads, and pending transfer proofs.

An unreadable claim cannot be overwritten as though nothing was recorded.
An authorized transfer remains outstanding until publication rotates its
exemption; a published transfer keeps its reporting proof until the caller
receipts it. Every read checks the phase-dependent exempt end. Why each read
answers as it does is in `docs/state-machine.md#pinned-state` ("Late
generation state").
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.late_split import (
    exemption_reading as _exemption_reading,
    rewrite_fields as _rewrite_fields,
    rewrite_values as _rewrite_values,
)


def carries_rewrite_authorization(state: PinnedState) -> bool:
    """Whether this comment carries any part of an authorization at all.

    Presence rather than truth, and presence of ANY member rather than of all
    of them, `null` included: a record a crash left half written, or one a
    hand edit damaged, claims just as loudly as a whole one.
    """
    return any(key in state.state_data for key in _rewrite_fields._AUTHORIZATION_KEYS)


def claims_the_exemption(state: PinnedState) -> bool:
    """Whether a group standing here claims the commit currently exempt.

    What a WRITER has to ask before it replaces one. A group whose phase-bound
    end is readable and is NOT the exempt one is the exception.

    Anything else counts, a missing or damaged phase or bound end included.
    """
    if not carries_rewrite_authorization(state):
        return False
    bound = _rewrite_fields._bound_end(state)
    if bound is None:
        return True
    return bound == _exemption_reading.read_exemption(state)


def outstanding_permission(state: PinnedState) -> bool:
    """Whether a group standing here says a push is still owed.

    The one question a caller may ask of a record it is not going to act on,
    and the answer is deliberately asymmetric. A permission is recognized as
    SPENT only from a record this build can vouch for entirely -- every field
    at its shape, the phase-bound end the commit the exemption names, and that
    phase `published` -- which is exactly what the write that spends one
    leaves, since it moves the exemption and the phase together. Read off the
    raw phase instead, a group carrying
    nothing else this build understands would announce itself as finished, and
    the approval standing beside it would be spent on an object id with
    neither the permit nor a reading behind it.

    Everything else that carries a group is a claim: a record missing a
    member, one bound to a commit this issue does not exempt, and one still at
    `authorized`. None of those has been shown to be over, and "not shown to
    be over" is the only reading a caller deciding whether to skip a
    measurement may act on.
    """
    if not carries_rewrite_authorization(state):
        return False
    authorization = read_rewrite_authorization(state)
    if authorization is None:
        return True
    return authorization.phase == _rewrite_values.LateRewritePhase.AUTHORIZED


def read_rewrite_authorization(
    state: PinnedState,
) -> _rewrite_values.LateRewriteAuthorization | None:
    """Return the transfer this issue's exemption was granted by, or None.

    None wherever the record cannot vouch for itself, which is every way it
    can fail to: a field that is missing, a group where only some of them are
    there, a value that is not the shape its field takes, a kind or a phase
    this build cannot account for, a digest taken under a scheme it does not
    compute, a stage that does not make its kind, and an end the phase
    binds to that is not the commit the exemption currently names -- the
    accepted one while the transfer stands at `authorized`, the rewritten one
    once the receipt has moved it.
    """
    recorded = {
        key: _formats.as_hex(state.get(key), lengths)
        for key, lengths in _rewrite_fields._HEX_SHAPES.items()
    }
    if not all(recorded.values()):
        return None
    if _rewrite_fields._bound_end(state) != _exemption_reading.read_exemption(state):
        return None
    bounded = _rewrite_fields._bounded_terms(state)
    if bounded is None:
        return None
    return _rewrite_values.LateRewriteAuthorization(
        rewrite=_rewrite_values.LateRewrite(
            kind=bounded["kind"],
            from_sha=recorded[_rewrite_fields.LATE_REWRITE_FROM_SHA],
            from_base_sha=recorded[_rewrite_fields.LATE_REWRITE_FROM_BASE_SHA],
            to_sha=recorded[_rewrite_fields.LATE_REWRITE_TO_SHA],
            to_base_sha=recorded[_rewrite_fields.LATE_REWRITE_TO_BASE_SHA],
            pr_number=bounded["pr_number"],
            source_stage=bounded["source_stage"],
            lease=recorded[_rewrite_fields.LATE_REWRITE_LEASE],
        ),
        phase=bounded["phase"],
        fingerprint=recorded[_rewrite_fields.LATE_REWRITE_FINGERPRINT],
        fingerprint_format=bounded["fingerprint_format"],
    )


def unreported_transfer(state: PinnedState) -> _rewrite_values.LateRewriteProof | None:
    """The proof a settled transfer still owes the sinks a record of, or None.

    None wherever there is nothing owed: a comment carrying no proof, one
    whose transfer this build cannot read back whole, one still outstanding,
    and one whose proof is not a reading this build knows.

    Answering None is not the same as saying the comment is sound, and the
    caller that has to know the difference asks `stranded_transfer_proof`
    beside this.
    """
    proof = _pinned_values.as_member(_rewrite_values.LateRewriteProof, state.get(_rewrite_fields.LATE_REWRITE_PROOF))
    if proof is None:
        return None
    authorization = read_rewrite_authorization(state)
    if authorization is None:
        return None
    if authorization.phase != _rewrite_values.LateRewritePhase.PUBLISHED:
        return None
    return proof


def stranded_transfer_proof(state: PinnedState) -> bool:
    """Whether a proof stands here that nothing can be reported from.

    False for the ordinary comment, which carries no proof at all.
    """
    if _rewrite_fields.LATE_REWRITE_PROOF not in state.state_data:
        return False
    return unreported_transfer(state) is None
