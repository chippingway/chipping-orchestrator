# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether the human behind an adjudicated commit is one this issue can show.

The exemption and the operator's authorization recorded on the `overrides`
owner are asked together here, and the answer it gives is the one the gate
acts on: a commit both of them name publishes without a reading only while
the contribution between the pair the authorization records still
fingerprints to its digest. A commit only the exemption names is measured,
unless the pull request this call froze already stands on it.
Both halves are held to naming ONE commit, and a publication debt is asked the
same question off its own recorded basis. Nothing here deletes an
unauthorized exemption, rewrites one, or reads one as consent.

Why an exemption alone is measured, what a debt's basis decides, and why a
rewrite transfer asks this owner first are in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("The size gate a
committed candidate passes" and "Authorizing one oversized candidate to
publish").
"""
from __future__ import annotations

import logging

from orchestrator.git.measurement import fingerprint as _fingerprint
from orchestrator.workflow.late_split import (
    exemption_reading as _exemption_reading,
    overrides as _overrides,
)
from orchestrator.workflow.stages.implementing import (
    late_approval_reading as _late_approval_reading,
    late_gate_models as _late_gate_models,
)

log = logging.getLogger("orchestrator.workflow")

# Why a commit an unauthorized exemption names still publishes, spelled as the
# gate's own log line reads it: the pull request is standing on it already, so
# there is nothing for a push to add and nothing for a hold to hold back.
_ON_ITS_PULL_REQUEST = "is the commit its pull request already stands on"


def _publishes_on_an_exemption(
    gate: _late_gate_models._Gate, candidate_sha: str,
) -> bool:
    """Whether an adjudication AND an operator both vouch for this commit.

    Both are exact-SHA claims and neither is widened here, and the
    authorization counts only where the pair it records still contributes
    the change its digest was taken over.
    A reading this host cannot take refuses on the same footing as one that
    disagrees, and what that costs is the measurement the gate would have
    taken anyway.
    """
    if not _exemption_reading.is_exempt(gate.state, candidate_sha):
        return False
    if not _overrides.is_authorized(gate.state, candidate_sha):
        return False
    return _contributes_what_was_authorized(gate)


def _contributes_what_was_authorized(gate: _late_gate_models._Gate) -> bool:
    """Whether the pair a human authorized still contributes what they read.

    Taken over the pair the RECORD names rather than over anything the
    checkout stands on or a base read now. A digest that disagrees and a
    reading this host could not take are one answer, and both cost the
    candidate a measurement rather than the
    decision behind it -- the authorization stays exactly where it is, and a
    host that comes back publishes what it says without asking anyone twice.
    """
    authorized = _overrides.read_publication_override(gate.state).publication
    contribution = _fingerprint._fingerprint_contribution(
        gate.worktree, authorized.base_sha, authorized.candidate_sha,
    )
    if contribution.digest == authorized.fingerprint:
        return True
    log.warning(
        "issue=#%d authorizes candidate %s over a contribution this host "
        "does not read back as the one it was authorized on (%s); measuring "
        "it rather than publishing a bypass nothing vouches for",
        gate.issue.number, authorized.candidate_sha,
        contribution.failure or "the digest disagrees",
    )
    return False


def _unauthorized_exemption(
    gate: _late_gate_models._Gate, candidate_sha: str,
) -> bool:
    """Whether this commit is exempt on a record no human stands behind.

    True for an exemption with no authorization beside it, and for one whose
    authorization this build cannot read back whole -- a member missing, a
    field hand-edited, a digest taken under a scheme this build does not
    compute, a reading at or under its own ceiling, and a recorded pair that
    no longer contributes the change the digest was taken over.

    False for every candidate no exemption names, which is the ordinary one.
    Nothing here is a claim about a commit this issue never adjudicated.
    """
    if not _exemption_reading.is_exempt(gate.state, candidate_sha):
        return False
    return not _publishes_on_an_exemption(gate, candidate_sha)


def _already_on_its_pull_request(
    gate: _late_gate_models._Gate, candidate_sha: str,
) -> str:
    """Why an adjudicated commit publishes untouched, or "" where it may not.

    Scoped to a commit an exemption names, so what this recognizes is
    adjudicated work already delivered rather than any head a remote happens
    to agree with, and read off the frozen entry and nothing else: the pull
    request this call froze has to be standing on this exact commit. An entry
    too damaged to name a publication is not
    evidence a pull request stands anywhere and answers nothing.

    Empty for the seam that froze none, which is the initial publication.
    """
    if gate.entry is None:
        return ""
    if not _exemption_reading.is_exempt(gate.state, candidate_sha):
        return ""
    standing = (
        gate.entry.is_frozen and gate.entry.published_sha == candidate_sha
    )
    return _ON_ITS_PULL_REQUEST if standing else ""


def _unauthorized_debt(gate: _late_gate_models._Gate, candidate_sha: str) -> bool:
    """Whether the push this commit is owed rests on grounds no human is shown to stand behind.

    Asked of the approval's own recorded basis rather than of the records
    standing around it. A basis of the gate's own answers no. The two an
    operator's gesture is behind, and a basis this build cannot read --
    absent, `null`, or spelled outside the vocabulary -- answer yes unless the
    exemption and its whole authorization prove out for this commit against
    the objects, whatever the exemption beside it says or omits.
    """
    basis = _late_approval_reading._approved_basis(gate.state)
    if basis and basis not in _late_approval_reading.AUTHORIZED_BASES:
        return False
    return not _publishes_on_an_exemption(gate, candidate_sha)
