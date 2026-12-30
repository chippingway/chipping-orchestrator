# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The readings of a verification transaction no guarded commit holds, taken as the last checks of its proof.

A guarded commit holds only what the pinned comment carries. Three of the things
a post and a settlement are decided on elsewhere are asked again here, since they
can move while a later request of the proof is answered: the issue (whether it is still live work, and
its requirements revision, `content_hash`'s to compute), the landing and base a
standing auto-rebase anchor holds the head to
(`verification_proof.ProofReading.anchored`), and the configuration the
commands are held to. The requests ahead of each write, and which transactions
make them, are in `docs/state-machine.md#pinned-state` ("The
verification-evidence transaction").

`unguarded_refusal` asks them in one order. Where an anchor stands, its proof
is asked first, and what it refuses stops none of the readings behind it. Then
the issue is fetched afresh (`live_issue`); where it reads and is live work
still, its requirements are hashed over that very reading, the comment walk
among them. The configuration, which costs no request, is asked last, and only
where the requirements prove. The post's own read of the thread, and the
commit's of the pinned comment, still follow.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.github import labels as _labels
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    verification_live_work as _live_work,
    verification_proof as _proof,
    verification_records as _records,
    verification_subject as _subject,
)
from orchestrator.workflow.engine.report_evidence_models import ReportEvidence, ReportEvidenceVerdict

log = logging.getLogger("orchestrator.workflow")


def live_issue(reading: _proof.ProofReading) -> Issue | ReportEvidence:
    """The issue read afresh, or the refusal that leaves nothing written.

    On a refusal nothing is to be written, not even an artifact's ledger entry:
    the issue is no longer live work, or it could not be read, its labels and
    state included (`verification_live_work.stands_aside`).
    """
    try:
        fresh = reading.gh.get_issue(reading.issue.number)
    except Exception:
        log.exception(
            "issue=#%d could not be re-read before publishing or settling its verification "
            "evidence", reading.issue.number,
        )
        return ReportEvidence(
            ReportEvidenceVerdict.HOLD, "the issue could not be re-read before the settlement",
        )
    try:
        aside = _live_work.stands_aside(fresh, _labels.workflow_label(fresh))
    except Exception:
        log.exception(
            "issue=#%d could not be read again for its labels and state before "
            "publishing or settling its verification evidence", fresh.number,
        )
        return ReportEvidence(
            ReportEvidenceVerdict.HOLD,
            "the issue's labels and state could not be re-read before the settlement",
        )
    if aside:
        return ReportEvidence(
            ReportEvidenceVerdict.DEFER,
            "the issue stopped being live work while the artifact was posted",
        )
    return fresh


def unguarded_refusal(
    reading: _proof.ProofReading, state: PinnedState, pending: _records.PendingEvidence,
) -> tuple[Issue | None, ReportEvidence | None]:
    """The issue the readings no guarded commit holds were taken over, and the refusal they come to for `pending`.

    `state` is the pinned comment the caller is about to write over, whose
    orchestrator comments the requirements hash leaves out. The issue is None
    where it would not read again or stopped being live work, with that as
    the refusal whatever the anchor's proof came to, for the caller to write
    nothing; otherwise the refusal is the anchor's, the requirements', or the
    configuration's, in that order, or None where all three prove.
    """
    anchored = reading.anchor_verdict()
    reading.observes(anchored)
    behind = live_issue(reading)
    if isinstance(behind, ReportEvidence):
        return None, behind
    revision = pending.binding.target.publication.requirements_revision
    refused = _subject.requirements_verdict(behind, state, revision) or _proof._context_verdict(pending.binding)
    reading.observes(refused)
    return behind, anchored or refused
