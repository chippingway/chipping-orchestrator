# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a late developer revision's reconciliation writes, and what becomes of the report its run captured.

Every write the reconciliation makes decides what becomes of the captured
report, and this owner makes those writes.

Which write hands the report on, what each is decided on, and what a refused
transfer leaves are in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What the humans
can still change while a candidate is frozen").
"""
from __future__ import annotations

import logging
from dataclasses import replace

from orchestrator.agents.models import AgentResult
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    completion_commits as _commits,
    completion_handoff as _handoff,
    completion_state as _completion_state,
    report_commits as _report_commits,
    report_delivery as _report_delivery,
    report_outcomes as _report_outcomes,
    report_record_values as _record_values,
    report_records as _report_records,
)
from orchestrator.workflow.engine.pinned_commit_models import ABSENT, CommitStatus, loaded, spelled
from orchestrator.workflow.late_split import phases as _late_phases, state as _late_state
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.implementing import captured_report as _captured_report
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# A park's write while the run's capture is pending: owning only what the tick
# moved, and decided on that capture still reading as the tick read it -- and,
# behind it, on every record the capture's handoff was frozen over
# (`lands_the_park`), as its transfer is.
_PARK = _report_commits.ReportWrite(
    frozenset(), decided_on=frozenset((_pinned_keys.DEVELOPER_COMPLETION,)),
)


def lands_the_revision(context: _LateContext, agent_result: AgentResult | None) -> bool:
    """Write the re-measured generation, handing the run's report on in that commit; False where that stops the tick.

    A captured report is transferred, the reconciliation riding it
    (`_handed_on`); one the capture still has to hold answers False, the
    state withheld with nothing more written. A run that finished on a
    report no capture holds has it recorded by the delivery's own recording,
    a park for a report that recording refuses answering False. Every other
    run is written whole in a write whose answer is not checked, and answers
    True.
    """
    state = context.state
    _late_state.write_late_generation(state, context.generation)
    if _pending(state, agent_result):
        handed = _handed_on(context, agent_result)
        if handed is not None:
            return handed
    if agent_result is not None and _report_outcomes._finished_on_a_report(agent_result):
        return not _report_delivery.recording_stops_the_tick(
            context.gh, context.issue, state, agent_result, WorkflowLabel.DECOMPOSING,
        )
    context.gh.write_pinned_state(context.issue, state)
    return True


def withdraws(context: _LateContext, agent_result: AgentResult | None) -> bool:
    """Retire the run's own pending capture behind a park handing its report to nobody; whether it settled."""
    if agent_result is None:
        return True
    return _captured_report.withdraws_the_capture(context.gh, context.issue, context.state, agent_result)


def lands_the_park(context: _LateContext, agent_result: AgentResult | None, *, keeps_the_report: bool) -> bool:
    """Write the staged park with the owner read it now owes, as one thing; False where that stops the tick.

    The read is claimed as `late_outcome._completed` claims it. A park that
    `keeps_the_report` lands as a re-measured candidate does
    (`lands_the_revision`), the report handed to the delivery in that commit.
    Any other lands through a guarded commit where the run's capture is still
    pending, decided on that capture and every record its handoff was frozen
    over reading as the tick read them -- a generation, a pair, a phase, or a
    watermark another road or a human moved since refuses it, so guidance a
    later candidate is owed is never consumed under the old one -- and a
    recovery's question is asked by the strict edit behind its own walk to the
    comment. A commit not confirmed as landed answers False -- an edit whose
    answer was lost may still have landed -- and which outcomes withhold the
    state is `ReportCommit.withholds`'s rule. With no capture pending it is a
    plain whole-state write whose answer is not checked, answering True.
    """
    context.generation = replace(
        context.generation.at_phase(_late_phases.LatePhase.OWNER_CHECK),
        owner_check_pending=True,
    )
    if keeps_the_report:
        return lands_the_revision(context, agent_result)
    state = context.state
    _late_state.write_late_generation(state, context.generation)
    if not _pending(state, agent_result):
        context.gh.write_pinned_state(context.issue, state)
        return True
    frozen = dict(_completion_state.read(state).handoff.frozen)
    commit = _report_commits.ReportCommit(context.gh, context.issue, state)
    landed = commit.lands(commit.staging(), _PARK.deciding_on(*frozen))
    return landed.status is CommitStatus.COMMITTED


def reports_on(context: _LateContext, agent_result: AgentResult | None, revised: str) -> bool:
    """Whether `revised` is the commit the run's pending capture reports on, where it left one; True where none.

    The capture froze the head the run left as it returned, and the report it
    holds is about that commit alone. A checkout that moved before the
    reconciliation read it again is one the report does not describe, so
    nothing of the reconciliation is written -- the state withheld, the
    guidance unread, the generation where it stood -- and the capture is left
    pending for the dispatcher's recovery, whose admission reads the checkout
    against it and retires it.
    """
    source = "" if agent_result is None else _captured_report.pending_source(context.state, agent_result)
    if not source or source == revised:
        return True
    context.state.withheld = True
    log.warning(
        "issue=#%d its checkout moved to %s after its late revision's report was captured over %s; reconciling "
        "nothing, for the recovery to decide on the capture",
        context.issue.number, revised, source,
    )
    return False


def _pending(state: PinnedState, agent_result: AgentResult | None) -> bool:
    """Whether `state` carries a pending capture of the very process `agent_result` came from."""
    return agent_result is not None and bool(_captured_report.pending_source(state, agent_result))


def _handed_on(context: _LateContext, agent_result: AgentResult) -> bool | None:
    """Transfer the run's pending capture with the reconciliation riding it; whether the revision landed.

    Decided, as every transfer is, on each record the capture's handoff was
    frozen over -- the split's children and ledgers among them -- so one
    recorded since refuses it with nothing written. True where it settled;
    False, the state withheld, wherever the capture still holds the report;
    None where a refusal for the report itself withdrew the capture, leaving
    that report to the delivery's own recording.
    """
    state = context.state
    handed = _handoff.transfer(
        context.gh, context.issue, state, agent_result.invocation,
        _report_records.HandedRun(WorkflowLabel.DECOMPOSING, retires=_staged_moves(state)),
    )
    if handed.settled:
        return True
    refusal = handed.refusal
    itself = refusal is _commits.CheckpointRefusal.UNRECORDABLE or isinstance(refusal, _record_values.RecordRefusal)
    if not state.withheld and itself and withdraws(context, agent_result):
        return None
    state.withheld = True
    log.warning(
        "issue=#%d could not hand the captured report of its late revision to the delivery (%s); keeping the "
        "capture and writing nothing more, for the recovery to decide on it on a later reading",
        context.issue.number, handed.refusal or handed.status,
    )
    return False


def _staged_moves(state: PinnedState) -> tuple:
    """Every field the tick moved since its comment last read, as `(field, value)`: ABSENT for one it dropped.

    The late record is rewritten whole (`late_split.state.write_late_generation`),
    so a member a re-measurement clears -- the replies it repaid among them --
    is dropped rather than spelled, and the transfer's commit carries that
    drop like any other move.
    """
    synced = {} if state.synced is None else loaded(state.synced)
    staged = state.state_data
    return tuple(
        (field, staged.get(field, ABSENT))
        for field in sorted(synced.keys() | staged.keys())
        if spelled(staged, field) != spelled(synced, field)
    )
