# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Finish a captured rewritten-head report refresh the dispatcher's recovery admitted, with no developer run.

Everything the refresh's own tick would have written past its run's accounting
is written from the capture alone, through the refresh's own disposition
(`report_refresh_outcomes._disposes_the_refresh`). A lineage the refresh was
entered over stood on more than the records its handoff froze, so it is asked
again first (`_lineage_stands`). The refresh answered no park, so finishing it
takes none down. What the admission held the capture to, and what each reading
retires or holds, is in `docs/state-machine.md#pinned-state` ("The
captured-completion recovery").
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.workflow.dev_session import captured_rereads as _rereads
from orchestrator.workflow.engine import (
    completion_checkpoint as _checkpoint,
    completion_effect as _effect,
    completion_records as _records,
    completion_recovery_models as _recovery_models,
    report_docs_lineage as _docs_lineage,
    report_rewrite_debt as _rewrite_debt,
)
from orchestrator.workflow.stages.implementing import captured_completion as _captured_completion
from orchestrator.workflow.stages.validating import (
    refresh_road as _refresh_road,
    report_refresh_models as _models,
    report_refresh_outcomes as _outcomes,
    review_report as _review_report,
)

log = logging.getLogger("orchestrator.workflow")


def recovers(admitted: _recovery_models.AdmittedCompletion) -> bool:
    """Record and settle the admitted capture's report as the refresh's own tick would have; True, since it is its.

    The debt is the one the admission proved the capture's
    (`completion_prerequisites`), read off the very reading it admitted.
    """
    if not _lineage_stands(admitted):
        return True
    capture, state = admitted.capture, admitted.state
    rebuilt = _captured_completion.settled_run(admitted, "report refresh")
    refresh = _models._ReportRefresh(
        admitted.gh, admitted.spec, admitted.issue, state, _rewrite_debt.read_rewrite_debt(state),
        requirements=capture.handoff.requirements_revision,
    )
    with _rereads.rereads(admitted):
        _outcomes._disposes_the_refresh(refresh, Path(capture.run.worktree), rebuilt)
    return True


def _lineage_stands(admitted: _recovery_models.AdmittedCompletion) -> bool:
    """Whether the lineage the refresh was entered over still stands, the issue read again behind it.

    False ends the tick. A refresh entered over no lineage stands on its frozen records alone,
    which its admission already held. A lineage nobody could read, and an issue that moved
    behind the reads, hold with nothing written. One proved gone has the capture's guarded
    invalidation asked for, inside `captured_rereads.rereads`, so a move landing behind the
    retirement's own reads holds the capture too.
    """
    if not _refresh_road.entered_over_a_lineage(admitted.capture):
        return True
    stands = _lineage_reading(admitted)
    if stands is not None and _effect.admitted_again(admitted).standing is not _recovery_models.Standing.APPLICABLE:
        stands = None
    if stands is None:
        log.warning(
            "issue=#%d could not establish that the lineage its captured report refresh was entered over still "
            "stands, or the issue moved while it was read; holding the tick with nothing written",
            admitted.issue.number,
        )
        return False
    if stands:
        return True
    capture = admitted.capture
    with _rereads.rereads(admitted):
        retired = _checkpoint.retire(
            admitted.gh, admitted.issue, admitted.state, capture.invocation, _records.RetirementReason.INVALIDATED,
        )
    log.info(
        "issue=#%d the lineage its captured report refresh was entered over no longer stands; retiring the "
        "capture of agent invocation %d/%s came to %s",
        admitted.issue.number, capture.invocation.ordinal, capture.invocation.nonce, retired.status.value,
    )
    return False


def _lineage_reading(admitted: _recovery_models.AdmittedCompletion) -> bool | None:
    """Whether the lineage proves and the approved report re-reads intact: False where refuted, None where unread.

    Asked as the report hold asked it before the launch
    (`report_refresh._refreshes_a_squashed_report`): the proof first, and
    the report re-read at its location only where it is proved.
    """
    state = admitted.state
    debt = _rewrite_debt.read_rewrite_debt(state)
    proof = _docs_lineage.refresh_verdict(admitted.spec, admitted.issue.number, state, debt)
    if not proof.proved:
        return None if proof.holds else False
    report, refusal = _review_report._settled_report(admitted.gh, state, _rewrite_debt.pinned_pull_request(state))
    if report is None:
        return False if refusal else None
    return True
