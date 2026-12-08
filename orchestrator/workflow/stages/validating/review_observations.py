# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Hand a live reviewer's verdict to the analytics recorder, named by the receipt its feedback post carries.

Only `review_disposition.VerdictInHand.returned_by` asks this, once per verdict
a tracked reviewer run returned that it puts in hand, before the verdict is
persisted: a verdict the stage drops before then -- its subject, evidence, or
standing moved during the run -- a verdict a later tick finds waiting, a
recovered handoff, a `/orchestrator continue` replay, and a restart hand nothing
here, and a result no tracked process produced -- no invocation stamped on it --
records nothing. The review is named by the receipt digest
(`feedback_posts.receipt_digest`), an approval's too, though it posts nothing,
which the recorder computes only with the sink on and inside its guard;
its findings are the numbered items of the feedback the verdict is persisted
with, read with the fences review findings are displayed by. Nothing here
writes the feedback, the post, or the pinned comment, no workflow decision
reads what is recorded, and the recorder raises nothing.
"""
from __future__ import annotations

from functools import partial

from orchestrator.observability.analytics.observations import recorder as _recorder, records as _records, reviews
from orchestrator.workflow.engine import review_findings_fences as _fences
from orchestrator.workflow.stages.validating import feedback_posts as _feedback_posts, review_verdicts as _verdicts
from orchestrator.workflow.stages.validating.models import _ReviewerDecision, _ReviewerRun
from orchestrator.workflow.state import WorkflowLabel, stage_name

# The stage a reviewer's records are attributed to, which names the road it ran on too.
_STAGE = stage_name(WorkflowLabel.VALIDATING)


def records_the_review(decision: _ReviewerDecision, returned: _verdicts.ReturnedVerdict) -> None:
    """Record the review `decision`'s run returned, persisted as `returned`; nothing where no tracked run did."""
    if decision.run.agent_result.invocation is None:
        return
    reference = partial(_feedback_posts.receipt_digest, returned)
    review = _observed(decision.run, returned.verdict)
    _recorder.record_review(review, reference, returned.feedback, _fences.markdown_code_blocks)


def _observed(run: _ReviewerRun, verdict: str) -> reviews.ObservedReview:
    """The review `run` returned `verdict` in, as analytics names it before its reference is computed."""
    report = run.subject.report
    observed = _records.ObservedRun(
        run.agent_result.invocation, _STAGE, _STAGE, run.subject.requirements_revision or None,
        report_requirements=None if report is None else report.requirements_revision,
    )
    return reviews.ObservedReview(observed, None, verdict, run.subject.commit, run.subject.report_identity)
