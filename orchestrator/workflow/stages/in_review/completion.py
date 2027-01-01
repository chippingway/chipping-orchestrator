# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A final docs pass's completion, as the ready ping announces the head it completed on.

Nothing here writes. What a completion qualifies, and what is proved over one in
place of the ordinary readiness proof, is in
`docs/state-machine.md#_handle_in_review-label-in_review` ("The readiness proof
at the ping").
"""
from __future__ import annotations

import logging
from typing import Any

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    final_docs_proof as _final_docs_proof,
    final_docs_records as _final_docs,
    verification_proof as _proof,
    verification_settlement_state as _settlement,
)
from orchestrator.workflow.engine.report_evidence_models import ReportEvidence, ReportEvidenceVerdict
from orchestrator.workflow.engine.verification_proof import ProofReading

log = logging.getLogger("orchestrator.workflow")

_ANOTHER_HEAD = ReportEvidence(
    ReportEvidenceVerdict.DEFER,
    "the final-documentation completion names another head than the one the ping would name",
)


def recorded(state: PinnedState) -> bool:
    """Whether the pinned comment records a final-documentation completion, whether or not it reads whole."""
    return state.get(_pinned_keys.DOCS_FINAL_PROVENANCE) is not None


def qualifies(state: PinnedState, head_sha: str) -> bool:
    """Whether a completion read whole names `head_sha` as the head its pass completed on."""
    final = _final_docs.read_final_docs(state)
    return final is not None and bool(head_sha) and final.final_head == head_sha


def readiness_verdict(reading: ProofReading, head_sha: str) -> ReportEvidence:
    """Prove the completion `reading.state` records for a ping naming `head_sha`; PROVED carries the pull request.

    Refused where it names another final head; one that will not read is the
    proof's own to refuse. Nothing is written.
    """
    final = _final_docs.read_final_docs(reading.state)
    if final is not None and final.final_head != head_sha:
        return _ANOTHER_HEAD
    return _final_docs_proof.final_docs_verdict(reading)


def evidence_stands(reading: ProofReading, pull_request: Any) -> bool | None:
    """Whether the evidence the completion rests on still stands; None where it could not be read.

    The completion's records as `reading.state` holds them first, then the context
    the named evidence was minted under (`_context_refusal`), then every artifact
    it rests on, re-read on `pull_request`, the one the proof read. False too
    where no completion reads whole.
    """
    final = _final_docs.read_final_docs(reading.state)
    if final is None:
        return False
    refused = (
        _final_docs_proof._recorded_refusal(reading, final)
        or _context_refusal(reading.state, final)
        or _final_docs_proof._artifacts_refusal(reading, final, pull_request)
    )
    if refused is None:
        return True
    log.info(
        "issue=#%d the evidence its final docs pass rests on %s: %s",
        reading.issue.number, "could not be read" if refused.holds else "no longer stands", refused.refusal,
    )
    return None if refused.holds else False


def _context_refusal(state: PinnedState, final: _final_docs.FinalDocs) -> ReportEvidence | None:
    """Refuse the evidence `final` names where it was minted under another verification context than now; or None.

    Asked behind `_recorded_refusal`, so evidence named is this issue's
    current evidence. A completion resting on none has only the claimed
    evidence's context to hold, which its artifact's re-read asks.
    """
    if final.evidence is None:
        return None
    return _proof._context_verdict(_settlement.read_current_evidence(state).binding)
