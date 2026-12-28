# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Proof that a recorded oversized authorization still names this exact contribution.

Both the trusted command and a resumed publication must fingerprint the
frozen candidate and base. A changed digest leaves the candidate unpublished.
Why the digest is re-taken is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("Authorizing one
oversized candidate to publish").
"""
from __future__ import annotations

import logging

from orchestrator.git.measurement import fingerprint as _fingerprint
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.workflow.late_split import (
    overrides as _overrides,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext

log = logging.getLogger("orchestrator.workflow")



def _proved_contribution(context: _LateContext):
    """Recompute what the frozen pair contributes, or None if it cannot."""
    generation = context.generation
    contribution = _fingerprint._fingerprint_contribution(
        _worktree_paths._worktree_path(context.spec, context.issue.number),
        generation.base_sha,
        generation.candidate_sha,
    )
    if contribution.is_fingerprinted:
        return contribution
    log.warning(
        "issue=#%d cannot fingerprint what candidate %s contributes (%s); "
        "leaving the authorization unread and the candidate parked",
        context.issue.number,
        generation.candidate_sha,
        contribution.failure,
    )
    return None


def _publishes_unsplit(context: _LateContext) -> bool:
    """Whether an operator's authorization still covers THIS candidate.

    Every frozen term is compared, then the contribution is fingerprinted
    AGAIN and held to the recorded digest. A reading this host cannot take is
    refused on the same footing as one that disagrees.
    """
    override = _overrides.read_publication_override(context.state)
    if override is None:
        return False
    publication = override.publication
    if not _names_this_candidate(publication, context.generation):
        return False
    contribution = _proved_contribution(context)
    if contribution is None:
        return False
    if contribution.digest == publication.fingerprint:
        return True
    log.warning(
        "issue=#%d has an authorization for candidate %s whose contribution "
        "no longer fingerprints to the digest it was recorded on; leaving the "
        "candidate unpublished",
        context.issue.number,
        context.generation.candidate_sha,
    )
    return False


def _names_this_candidate(publication, generation) -> bool:
    """Whether the record's frozen terms are the ones on the record now.

    The cheap half of the question, asked first so a record about another
    candidate costs no reading at all. What it establishes is only that the
    two agree about which pair, how much, and against which ceiling -- the
    digest beside it is what establishes that the pair still contributes what
    a human was shown.
    """
    return (
        publication.candidate_sha == generation.candidate_sha
        and publication.base_sha == generation.base_sha
        and publication.additions == generation.additions
        and publication.threshold == generation.threshold
    )
