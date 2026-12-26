# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Record unmeasured publication debt and discard approvals for superseded candidates.

The candidate, frozen lease, permission basis, and route spends stay
together. Staging lets a transfer write that debt with its own permission;
the ordinary verdict persists it before the push that owes its receipt.
Routing spends the caller's owed fields before the issue changes labels.
Why each goes down before the push is in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

import logging

from orchestrator.workflow.late_split import (
    state as _late_state,
)
from orchestrator.workflow.stages.implementing import (
    late_approval_reading as _late_approval_reading,
    late_approval_state as _late_approval_state,
    late_gate_models as _late_gate_models,
)

log = logging.getLogger("orchestrator.workflow")



def _frozen_lease(gate: _late_gate_models._Gate) -> str:
    """The head an approval on the published side is pinned to.

    Empty for a call taken before anything was published, which is what makes
    the implementing seam's push take its own reading of the remote.
    """
    if gate.entry is None:
        return ""
    return gate.entry.published_sha


def _supersedes_approval(gate: _late_gate_models._Gate, candidate_sha: str) -> None:
    """Drop an approval this publication is going past.

    An approval names one commit and says that commit is owed a push. A tick
    publishing a DIFFERENT one has moved past the debt rather than paid it.

    An approval naming the commit in hand is left exactly where it is: it is
    still owed, and the handoff that carries it is what spends it -- so a
    publication that parks instead comes back to a record that still says
    which commit the issue is waiting on.
    """
    approved = _late_approval_reading._approved_commit(gate.state)
    if not approved or approved == candidate_sha:
        return
    log.info(
        "issue=#%d is publishing %s and no longer owes a push for approved "
        "commit %s; dropping it rather than holding the branch for work "
        "nothing is going to publish",
        gate.issue.number, candidate_sha or "a candidate it did not name",
        approved,
    )
    _late_approval_state._forget_approval(gate.state)


def _owed_by_an_unmeasured_push(
    gate: _late_gate_models._Gate, candidate_sha: str, lease: str, basis: str = "",
) -> None:
    """Name the commit an unmeasured publication owes a push for, durably.

    Only where the push will MOVE the publication, and never over a debt the
    issue already carries for the commit; what the route still owes rides the
    same write. `lease` is the head the push is pinned to -- the entry's, or
    the caller's own reading where the switch kept the candidate out of the
    gate.
    """
    if _stages_unmeasured_debt(gate, candidate_sha, lease, basis):
        gate.gh.write_pinned_state(gate.issue, gate.state)


def _stages_unmeasured_debt(
    gate: _late_gate_models._Gate, candidate_sha: str, lease: str, basis: str = "",
) -> bool:
    """Put the debt an unmeasured push owes in memory, and say whether it did.

    The rule above without the write, so an owner that has its OWN write to
    make can carry the debt out on it rather than one behind it.

    What the debt RESTS on is handed DOWN from the answer that admitted the
    candidate rather than re-derived here (`_GateVerdict` says why).

    A road that carried nothing records the ordinary unmeasured basis, and so
    does a value from outside this build's own vocabulary: what a caller
    cannot name is not a claim the record may carry.
    """
    if _late_approval_reading._approved_commit(gate.state) == candidate_sha:
        return False
    if not lease or lease == candidate_sha:
        return False
    log.info(
        "issue=#%d is publishing unmeasured candidate %s onto a pull request "
        "standing at %s; recording the debt before the push that pays it",
        gate.issue.number, candidate_sha, lease,
    )
    admitted = _late_approval_reading.LateApprovalBasis.UNMEASURED
    if basis in tuple(_late_approval_reading.LateApprovalBasis):
        admitted = _late_approval_reading.LateApprovalBasis(basis)
    _late_approval_state._approve(gate.state, candidate_sha, lease, admitted)
    _late_state.write_late_spends(gate.state, gate.spends.fields)
    return True


def _spent(gate: _late_gate_models._Gate) -> None:
    """Close the route bookkeeping this hold's caller will never get to.

    Only the ROUTED hold spends. A reading nobody could take also stops the
    tick with a generation on the pinned comment, and that one is a park: the
    developer's work is still pending and its round is not spent.
    """
    _late_gate_models._spend(gate.state, gate.spends)
