# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One late adjudication, from the pull-request hold to the run it settles.

This owner keeps the order of the late mode's steps, each owned beside it:
admission, park retirement, content settlement, then a recorded answer reused
-- a short circuit of the spawn -- or one fresh adjudication bought.

What the humans have said since the candidate was frozen is settled
deliberately before that short circuit rather than after it: an answer to a
categorized question has to be able to drop the recorded outcome, and a
recorded outcome consulted first would suppress the very spawn the answer
earns.

The coordinator's place in the stage is in
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing`, and
what each step guarantees in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a late
adjudication is asked, and what it may answer" through "What the humans can
still change while a candidate is frozen").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.stages.decomposition import (
    late_admission as _late_admission,
    late_completion as _late_completion,
    late_execution as _late_execution,
    late_guidance as _late_guidance,
    late_outcome as _late_outcome,
    late_parks as _late_parks,
    late_run_reading as _late_run_reading,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.decomposition.late_result_models import _LateAdjudicationRun

log = logging.getLogger("orchestrator.workflow")


def _adjudicate_late_generation(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
) -> _LateAdjudicationRun:
    """Adjudicate this issue's recorded late generation, if it has a live one.

    The whole late question in one call: hold the pull request the candidate
    stands on, settle what the humans have said since the candidate was
    frozen, then reuse a completed answer or spawn for a new one and settle
    what it decided. That settlement runs inside this call, behind the owner
    read a finished run passes (`late_completion._guarded`), so it may
    publish the candidate and hand the label on, or run the split
    transaction. The returned disposition says what the call came to.

    The admission gate is where a record naming no branch live work may use is
    refused (`late_admission._blocked_before_running`), so nothing below it --
    a park retired, a reply reconciled, a recorded answer settled, an
    adjudicator charged and spawned -- runs over one.
    """
    context = _LateContext(
        gh=gh,
        spec=spec,
        issue=issue,
        state=state,
        generation=_late_state.read_late_generation(state),
    )
    blocked = _late_admission._blocked_before_running(context)
    if blocked is not None:
        return _late_outcome._finished(context, blocked)
    retired = _late_parks._retire_park(context)
    settled = _late_guidance._reconcile_late_content(context)
    if settled.disposition is not None:
        return _late_outcome._finished(context, settled.disposition)
    retired = retired and not settled.persisted
    recorded = _late_run_reading._read_late_run(state)
    if recorded.answers(context.generation) and not context.generation.owed_replies:
        log.info(
            "issue=#%d late generation %d already decided as %s; not "
            "spawning a second adjudication",
            issue.number, context.generation.generation, recorded.verdict,
        )
        return _late_completion._guarded(
            context, _late_outcome._reused(context, recorded, retired=retired),
        )
    return _late_execution._run_and_decide(context)
