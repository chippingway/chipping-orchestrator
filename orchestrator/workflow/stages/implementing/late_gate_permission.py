# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Determine why a named candidate may publish without another measurement.

An exemption requires its operator authorization, a debt requires its
permission, and a past push requires its publication receipt. The switch
only admits new work after these existing records have answered. Why each
record may skip the reading is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("The size gate a
committed candidate passes").
"""
from __future__ import annotations

from orchestrator import config
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.implementing import (
    late_approval_reading as _late_approval_reading,
    late_authority as _authority,
    late_delivery as _delivery,
    late_publication_state as _late_publication_state,
    late_transfer_reading as _late_transfer_reading,
)
from orchestrator.workflow.stages.implementing.late_gate_models import _Gate

_ADJUDICATED = "was adjudicated as one change an operator authorized"

_APPROVED = "is the commit this gate approved and has still to push"

_PUBLISHED = "is the commit this stage has already pushed"

_SWITCHED_OFF = "is new work the size gate is switched off for"


def _admitted_by(decided: str) -> str:
    """The basis the debt a candidate admitted without a reading rests on.

    One road past the measurement is a human's -- the exemption an operator
    authorized -- and the debt it leaves may be spent only while that
    authorization can still be read. Every other road is a record this
    workflow made for itself and re-derives on the next tick, so the debt
    behind one answers for its own bypass and the tick after a crash spends it
    without asking anybody.
    """
    if decided != _ADJUDICATED:
        return str(_late_approval_reading.LateApprovalBasis.UNMEASURED)
    return str(_late_approval_reading.LateApprovalBasis.ADJUDICATION)


def _approved_on_a_reading(
    gate: _Gate, candidate_sha: str,
) -> bool:
    """Whether this commit's debt rests on a decision this gate already made.

    Not where an OUTSTANDING transfer permission stands beside the approval,
    whatever commit it names, and not where the debt rests on an exemption
    nothing authorizes (`late_authority`).
    """
    if _late_approval_reading._approved_commit(gate.state) != candidate_sha:
        return False
    if _authority._unauthorized_debt(gate, candidate_sha):
        return False
    return not _late_transfer_reading._licensed_by_a_permit(gate.state)


def _already_decided(
    gate: _Gate,
    candidate_sha: str,
    delivered: _delivery._Delivered,
) -> str:
    """Why the RECORD says this commit needs no reading, or "" if it does not.

    Asked in order: an authorized exemption, an exempt commit the frozen pull
    request already stands on, the gate's own approval, and a
    publication receipt `late_delivery` vouches for. Each names one commit and
    only it.
    """
    if _authority._publishes_on_an_exemption(gate, candidate_sha):
        return _ADJUDICATED
    standing = _authority._already_on_its_pull_request(gate, candidate_sha)
    if standing:
        return standing
    if _approved_on_a_reading(gate, candidate_sha):
        return _APPROVED
    if _late_publication_state._published_commit(gate.state) != candidate_sha:
        return ""
    vouched = _delivery._receipt_answers_alone(gate, delivered, candidate_sha)
    return _PUBLISHED if vouched else ""


def _needs_no_measuring(
    gate: _Gate,
    recorded: LateGeneration,
    candidate_sha: str,
    delivered: _delivery._Delivered,
) -> str:
    """Why this commit publishes without a reading, or "" where it needs one.

    The records that say a commit was already decided about come first, and
    `_already_decided` beside this owns all of them, the publication its own
    pull request already carries included.

    The switch is the last answer and is asked last, here rather than at the
    door, because an approval or a record naming some OTHER commit keeps a
    candidate in the gate only until its head is proved: past that it is new
    work, which the switch keeps out. A record about THIS commit, and a call
    `answering` a reading the gate itself took, are not new work.
    """
    decided = _already_decided(gate, candidate_sha, delivered)
    if decided:
        return decided
    already_read = (
        recorded.candidate_sha == candidate_sha or gate.answering
    )
    if config.DECOMPOSE or already_read:
        return ""
    return _SWITCHED_OFF
