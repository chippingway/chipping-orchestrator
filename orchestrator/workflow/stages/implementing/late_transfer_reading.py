# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read pending rewrite permissions and their existing operator authorization.

Only an authorized outstanding permission names a recoverable rewrite.
A damaged claim cannot be overwritten as a grant, and a standing grant
must agree with the fingerprint taken by this reading. A refusal here
moves nothing; what the candidate meets past it is `late_gate`'s. The permit
these readings serve is on `docs/state-machine.md#pinned-state` ("Exemption
identity and rotation").
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.late_split import (
    rewrite_reading as _rewrite_reading,
    rewrite_values as _rewrite_values,
)
from orchestrator.workflow.stages.implementing import (
    late_authority as _authority,
    late_gate_models as _late_gate_models,
)

_UNAUTHORIZED_EXEMPTION = (
    "no operator authorization stands behind the exemption for `{accepted}`"
)

_UNREADABLE_AUTHORIZATION = (
    "this issue already claims a transfer onto the commit it exempts and the "
    "record of it is not one this build can read"
)

_DISAGREEING_AUTHORIZATION = (
    "the permission standing here records `{recorded}` as the contribution it "
    "was granted over and this reading takes `{recomputed}`"
)


def _outstanding_rewrite(
    state: PinnedState, candidate_sha: str,
) -> _rewrite_values.LateRewrite | None:
    """The rewrite a standing permission still licenses for this commit.

    None for anything else: a comment carrying no permission, one this build
    cannot read whole, one already spent, and one naming some other commit.
    """
    authorization = _rewrite_reading.read_rewrite_authorization(state)
    if authorization is None or authorization.rewrite.to_sha != candidate_sha:
        return None
    if authorization.phase != _rewrite_values.LateRewritePhase.AUTHORIZED:
        return None
    return authorization.rewrite


def _licensed_by_a_permit(state: PinnedState) -> bool:
    """Whether a transfer permission not shown to be spent stands here.

    Asked of the permission whatever commit it names, so an approval beside
    one is not reused even when the permission is unreadable or names another
    commit; what counts as outstanding is
    `rewrite_reading.outstanding_permission`'s.
    """
    return _rewrite_reading.outstanding_permission(state)


def _unauthorized_exemption(
    gate: _late_gate_models._Gate, rewrite: _rewrite_values.LateRewrite,
) -> str:
    """Why the exemption this would move licenses nothing, or "".

    An exemption with no operator authorization proved behind it -- none at
    all, or one this build cannot read back whole -- refuses. Asked through
    the owner the GATE asks it through (`late_authority`), so an authorization
    means the same thing on both roads past the measurement.
    """
    if _authority._publishes_on_an_exemption(gate, rewrite.from_sha):
        return ""
    return _UNAUTHORIZED_EXEMPTION.format(accepted=rewrite.from_sha)


def _unreadable_authorization(
    gate: _late_gate_models._Gate, rewrite: _rewrite_values.LateRewrite,
) -> str:
    """Why a claim already standing here forbids replacing it, or "".

    Refuses where a group claiming the commit this issue exempts cannot be
    read back whole -- a member missing, a field hand-edited, a kind or a
    phase from somewhere else -- and leaves the record exactly as it stands
    until a human settles the comment. A group naming some other commit is
    not that claim. Why a grant may not overwrite the one and replaces the
    other is in `docs/state-machine.md#pinned-state` ("Accepted candidate").
    """
    if not _rewrite_reading.claims_the_exemption(gate.state):
        return ""
    if _rewrite_reading.read_rewrite_authorization(gate.state) is None:
        return _UNREADABLE_AUTHORIZATION
    return ""


def _disagreeing_authorization(gate: _late_gate_models._Gate, fingerprint: str) -> str:
    """Why the digest a standing permission recorded is not this one, or "".

    The one field of an authorization that says what it was GRANTED over
    rather than what it is about, and the only one no other question here
    reaches: the ends are checked against the evidence, the publication
    against the entry, and the exemption against the record -- while the
    digest between them would otherwise be carried forward untested and
    written back as whatever this reading happened to take. A digest that
    disagrees with the contribution in front of it refuses the permit and
    leaves the record exactly as it stands, since nothing here knows which of
    the two the human ruled on.

    Asked only of a group claiming the commit this issue exempts that reads
    back whole; an unreadable one is `_unreadable_authorization`'s refusal.
    """
    if not _rewrite_reading.claims_the_exemption(gate.state):
        return ""
    authorization = _rewrite_reading.read_rewrite_authorization(gate.state)
    if authorization is None or authorization.fingerprint == fingerprint:
        return ""
    return _DISAGREEING_AUTHORIZATION.format(
        recorded=authorization.fingerprint, recomputed=fingerprint,
    )
