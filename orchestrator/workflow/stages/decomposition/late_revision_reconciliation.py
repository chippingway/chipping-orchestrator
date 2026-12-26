# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The checkout a finished developer run left, proved and re-frozen.

This owner proves the tree clean, re-freezes the commit it ends on, decides
whether an UNCHANGED commit is an answer, and writes the result -- the
re-measured candidate or the park -- with the owner read it now owes, ahead
of that read and of anything said. What is proved, when an unchanged commit
passes, and what the read owes are in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What the humans
can still change while a candidate is frozen" and "The owner read a finished
run has to pass").

Nothing here reaches back to the entry coordinator. The roads in -- the
guidance that bought a developer run, the bare continue that re-reads a run
which already finished, and the dispatcher's recovery of a run whose captured
report a hold kept from this reconciliation (`captured_revision`) -- call in
from there, and a reconciliation that had to ask what brought it would be
deciding the caller's question again.
"""
from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path

from orchestrator import config
from orchestrator.git.measurement import additions as _measurement
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.workflow.engine import (
    comments as _comments,
    messages as _messages,
    report_outcomes as _report_outcomes,
    report_refusal_notices,
)
from orchestrator.workflow.late_split import (
    events as _events,
    overrides as _overrides,
    phases as _late_phases,
    telemetry as _telemetry,
)
from orchestrator.workflow.late_split.models import LateFailure
from orchestrator.workflow.stages.decomposition import (
    late_content_models as _late_content_models,
    late_outcome as _late_outcome,
    late_owed_replies as _late_owed_replies,
    late_owner as _late_owner,
    late_park_state as _late_park_state,
    late_parks as _late_parks,
    late_result_models as _late_result_models,
    late_revision_landing as _late_revision_landing,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext, _OwnerState

log = logging.getLogger("orchestrator.workflow")

_DECOMPOSING_STAGE = "decomposing"

_REMEASURED_NOTICE = (
    ":triangular_ruler: the revised candidate `{revised}` adds {additions} "
    "lines over `{base}` (ceiling {threshold}); adjudicating it as "
    "generation {generation}."
)

_DIRTY_PARK = (
    "the developer was resumed against your guidance but left changes in the "
    "worktree (or the tree could not be read), so nothing was re-measured "
    "and the recorded candidate is unchanged. Commit or clear what is there, "
    "then reply `/orchestrator continue` -- that re-reads the checkout "
    "without paying for another developer run."
)

_UNREADABLE_HEAD_PARK = (
    "the developer was resumed against your guidance, but the commit its "
    "worktree ends on could not be read, so there is nothing to re-measure. "
    "Restore the checkout on this host, then reply `/orchestrator continue` "
    "to re-read it."
)

_UNMEASURED_PARK = (
    "the revised candidate `{revised}` could not be measured ({failure}), so "
    "it is not being adjudicated and the recorded generation is unchanged. A "
    "candidate whose size is unknown is not a small one. Settle what the "
    "reading stopped on, then reply `/orchestrator continue` to re-measure "
    "the same commit."
)

_SAID_NOTHING = "(the developer returned no message)"

_UNANSWERED_PARK = (
    "the developer was resumed against your guidance and left the committed "
    "candidate exactly as it was, without vouching for it -- so there is "
    "nothing new to measure and nothing saying the existing commit already "
    "covers what you asked. The recorded generation is unchanged. Here is "
    "what it said:\n\n{reply}\n\nReply with the answer it needs, or with "
    "`/orchestrator continue` to accept the commit as it stands and measure "
    "it again."
)


def _reconcile_revised_candidate(
    context: _LateContext, worktree: Path, agent_result=None, *, repays: bool = False,
) -> _late_content_models._LateContentSettlement:
    """Prove the tree clean, freeze what it ends on, and measure it again.

    A dirty tree, or one whose status read established nothing, parks. An
    unchanged commit nobody vouched
    for parks with the reply quoted rather than being re-measured as an
    answer.

    `agent_result` is absent when no developer ran this tick -- the retry a
    human's own `/orchestrator continue` drives. A recovery hands the result
    rebuilt from the run's capture, which is this run's as surely as a live
    return.

    A run whose report was captured is held to the commit that capture froze:
    a head read again as anything else is a checkout the report is not about,
    and nothing of the reconciliation is written over it
    (`late_revision_landing.reports_on`).

    `repays` is the caller's word that the run worked to the end on a prompt
    that quoted the owed replies whole, so a candidate re-measured off it
    answers them; nothing that parks here does.
    """
    tree = _worktree_status._worktree_status(worktree)
    if not tree.readable or tree.paths:
        return _parked(
            context, _DIRTY_PARK,
            reason=_late_park_state.PARK_REVISION_DIRTY, agent_result=agent_result,
        )
    revised = _verification_probes._head_sha(worktree)
    if not revised:
        return _parked(
            context, _UNREADABLE_HEAD_PARK,
            reason=_late_park_state.PARK_REVISION_UNMEASURED, agent_result=agent_result,
        )
    if not _late_revision_landing.reports_on(context, agent_result, revised):
        return _late_content_models._LateContentSettlement(
            disposition=_late_result_models._LateDisposition.DEFERRED,
        )
    if revised == context.generation.candidate_sha and not _vouched_for(
        agent_result,
    ):
        return _parked(
            context,
            _UNANSWERED_PARK.format(reply=_quoted_reply(agent_result)),
            reason=_late_park_state.PARK_REVISION_UNANSWERED,
        )
    return _remeasured(context, worktree, revised, agent_result, repays=repays)


def _vouched_for(agent_result) -> bool:
    """Whether an unchanged commit is a real answer rather than a non-answer.

    No run at all is one (a human's own `/orchestrator continue`), and so is
    a run that carries the `ACK:` marker or finished on a report outcome,
    and nothing else counts: prose that merely sounds like agreement is
    exactly what the marker exists to keep out.
    """
    if agent_result is None or _report_outcomes._finished_on_a_report(agent_result):
        return True
    return _messages._drift_ack_reason(
        agent_result.last_message or "",
    ) is not None


def _quoted_reply(agent_result) -> str:
    """The developer's own words, for the human the park hands the issue to.

    Quoted rather than summarized because the commonest reason to be here is a
    question, and a question paraphrased is one the human answers wrong.
    """
    said = (agent_result.last_message or "").strip() if agent_result else ""
    quoted = _messages._as_blockquote(said or _SAID_NOTHING)
    return quoted + report_refusal_notices.snapshot_placement_note(agent_result)


def _remeasured(
    context: _LateContext, worktree: Path, revised: str, agent_result, *, repays: bool,
) -> _late_content_models._LateContentSettlement:
    """Re-freeze this candidate under the ceiling as it stands now.

    The generation counter advances even when the commit did not, and an
    operator's authorization to publish is dropped.

    The write that records all of it hands the run's captured report to the
    delivery too, where it has one (`late_revision_landing.lands_the_revision`);
    one that does not settle is DEFERRED with nothing more written or said.
    """
    measured = _measurement._measure_candidate(
        context.spec, worktree, revised,
    )
    if not measured.is_measured:
        _late_outcome._emit_failure(
            context,
            LateFailure.MEASUREMENT_FAILED,
            measured.failure,
            measured.detail,
        )
        return _parked(
            context,
            _UNMEASURED_PARK.format(
                revised=revised, failure=measured.failure,
            ),
            reason=_late_park_state.PARK_REVISION_UNMEASURED, agent_result=agent_result, keeps_the_report=True,
        )
    context.generation = replace(
        context.generation,
        generation=context.generation.generation + 1,
        candidate_sha=measured.candidate_sha,
        base_sha=measured.base_sha,
        threshold=config.MAX_ADDED_LINES,
        additions=measured.additions,
        phase=_late_phases.LatePhase.MEASURING,
        # The split transaction's own receipts belong to the generation that
        # wrote them and go with it.
        split_children=(),
        links_announced=False,
        # The owner read this run still owes goes down WITH the result, in the
        # one write.
        owner_check_pending=True,
    )
    if repays:
        _late_owed_replies._repaid(context)
    _overrides.clear_publication_override(context.state)
    _late_parks._answer_park(context)
    if not _late_revision_landing.lands_the_revision(context, agent_result):
        return _late_content_models._LateContentSettlement(
            disposition=_late_result_models._LateDisposition.DEFERRED,
        )
    _telemetry.emit_late_event(
        context.gh,
        _events.LateEvent(family=_events.LateEventFamily.MEASUREMENT),
        context.generation,
        stage=_DECOMPOSING_STAGE,
    )
    return _guarded_revision(
        context,
        _late_result_models._LateDisposition.REVISED,
        announce=_REMEASURED_NOTICE.format(
            revised=measured.candidate_sha,
            additions=measured.additions,
            base=measured.base_sha,
            threshold=config.MAX_ADDED_LINES,
            generation=context.generation.generation,
        ),
    )


def _guarded_revision(
    context: _LateContext,
    settled: _late_result_models._LateDisposition,
    *,
    announce: str = "",
) -> _late_content_models._LateContentSettlement:
    """Read the owner again now the developer has finished, and report it.

    `announce` is said only once the read comes back open.
    A recovery's read that a control or a relabel holds (`_OwnerState.HELD`)
    ends the tick with nothing more written or said, and so does
    a settlement that did not land, its state withheld, or one whose issue a
    control holds as the notice would go out (`late_owner._may_post`).
    """
    owner = _late_owner._guarded_owner(context)
    if owner == _OwnerState.CLOSED:
        return _late_content_models._LateContentSettlement(
            disposition=_late_result_models._LateDisposition.CANCELLED, persisted=True,
        )
    if owner == _OwnerState.UNREADABLE:
        return _late_content_models._LateContentSettlement(
            disposition=_late_result_models._LateDisposition.PARKED, persisted=True,
        )
    if owner == _OwnerState.HELD:
        return _late_content_models._LateContentSettlement(
            disposition=_late_result_models._LateDisposition.DEFERRED, persisted=True,
        )
    if announce and _late_owner._may_post(context):
        _comments._post_issue_comment(
            context.gh, context.issue, context.state, announce,
        )
        _late_park_state._persist(context)
    return _late_content_models._LateContentSettlement(disposition=settled, persisted=True)


def _parked(
    context: _LateContext, message: str, *, reason: str, agent_result=None, keeps_the_report: bool = False,
) -> _late_content_models._LateContentSettlement:
    """Hand the issue back with the generation exactly as it arrived.

    The park is staged and written, with the consumed guidance and the owed
    read, before the guard and before anything is said. A park
    `keeps_the_report` where the commit is clean and only could not be
    measured, handing the run's report to the delivery in the park's own
    write; any other withdraws a capture `agent_result`'s run left pending
    right behind that write. A withdrawal that
    does not settle stops there, the park standing with its notice owed and
    the owner read claimed, for the next dispatch to decide on the capture.
    """
    log.error(
        "issue=#%d the revised candidate could not be reconciled (%s)",
        context.issue.number, reason,
    )
    _late_parks._stage_park(context, message, reason=reason)
    if not _late_revision_landing.lands_the_park(context, agent_result, keeps_the_report=keeps_the_report):
        return _late_content_models._LateContentSettlement(
            disposition=_late_result_models._LateDisposition.DEFERRED,
        )
    if not _late_revision_landing.withdraws(context, agent_result):
        return _late_content_models._LateContentSettlement(
            disposition=_late_result_models._LateDisposition.PARKED, persisted=True,
        )
    return _guarded_revision(context, _late_result_models._LateDisposition.PARKED)
