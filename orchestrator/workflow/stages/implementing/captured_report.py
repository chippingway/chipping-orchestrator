# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The report a run's capture holds, handed to the delivery or withdrawn, as its disposition decides.

Where the run's own capture stands pending, the recording is the capture's
transfer, and the run's own only once a transfer refused for the report itself
has withdrawn the capture (`completion_handoff` says why a report has one
durable owner). A run with no capture of its own is recorded by the delivery's
own recording.

A withdrawal that does not settle withholds the state and holds the tick, and
so does a transfer that does not, unless its capture is then withdrawn. How a
disposition hands a capture on is in
`docs/state-machine.md#_handle_implementing-label-workflowimplementing`.
"""
from __future__ import annotations

import json
import logging
from dataclasses import replace

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.workflow.engine import (
    completion_checkpoint as _checkpoint,
    completion_commits as _commits,
    completion_handoff as _handoff,
    completion_records as _records,
    completion_state as _completion_state,
    pinned_commit_models as _commit_models,
    report_delivery as _report_delivery,
    report_record_room as _room,
)
from orchestrator.workflow.engine.report_records import HandedRun
from orchestrator.workflow.stages.implementing import state as _state
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


def recording_stops_the_tick(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    agent_result: AgentResult,
    route: WorkflowLabel | HandedRun = _state._REPORT_ROUTE,
) -> bool:
    """Record what a finished run wrote, or hold the tick over it; True is a tick this ended.

    The run's own pending capture is handed to the delivery -- on a
    recovery, refused where its admission no longer reads as it did
    (`captured_rereads`) -- with what the tick settled around the run and
    what its road retires with the report
    (`HandedRun.retires`) riding that very commit, decided on what that road
    decides its recording on (`HandedRun.decided_on`). Anything else is the
    delivery's to record or refuse under `route`
    (`report_delivery.recording_stops_the_tick`), a captured report whose
    transfer is refused for itself included, once its capture is withdrawn.
    """
    pending = _pending_of(state, agent_result)
    if pending is None:
        return _report_delivery.recording_stops_the_tick(gh, issue, state, agent_result, route)
    answering = route if isinstance(route, HandedRun) else HandedRun(route)
    behind = replace(answering, retires=_staged_moves(state) + answering.retires)
    handed = _handoff.transfer(gh, issue, state, pending.invocation, behind)
    if handed.settled:
        return False
    refused_for_itself = handed.refusal is _commits.CheckpointRefusal.UNRECORDABLE or isinstance(
        handed.refusal, _room.RecordingRefusal,
    )
    if not state.withheld and refused_for_itself and withdraws_the_capture(gh, issue, state, agent_result):
        return _report_delivery.recording_stops_the_tick(gh, issue, state, agent_result, route)
    state.withheld = True
    log.warning(
        "issue=#%d could not hand the captured report of agent invocation %d/%s to the delivery (%s); "
        "publishing nothing and writing nothing more, for the recovery to decide on a later reading",
        issue.number, pending.invocation.ordinal, pending.invocation.nonce, handed.refusal or handed.status,
    )
    return True


def withdraws_the_capture(
    gh: _client.GitHubClient, issue: Issue, state: _pinned_state.PinnedState, agent_result: AgentResult,
) -> bool:
    """Retire the run's own pending capture as invalidated, its report handed to nobody by it; whether it settled.

    True where the run left no capture pending, and where the retirement
    settled; False -- the state withheld -- where it did not.
    """
    pending = _pending_of(state, agent_result)
    if pending is None:
        return True
    retired = _checkpoint.retire(gh, issue, state, pending.invocation, _records.RetirementReason.INVALIDATED)
    if retired.settled:
        return True
    state.withheld = True
    log.warning(
        "issue=#%d could not retire the captured completion of agent invocation %d/%s beside its park (%s); "
        "writing nothing more, for the recovery to decide on a later reading",
        issue.number, pending.invocation.ordinal, pending.invocation.nonce, retired.refusal or retired.status,
    )
    return False


def parks_beside_the_capture(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    agent_result: AgentResult,
    *,
    unread: bool,
) -> bool:
    """Whether a park that hands the run's report to nobody may go on, the run's own capture settled for it first.

    `unread` is a park over a reading that did not return rather than one
    the branch or the record refused. A pending capture of the run's own still
    holds the report the next tick can prove, so there it is kept and the tick
    held, its state withheld and nothing written; False. With none pending
    nothing is withheld, and the park may go on. Every other park withdraws the
    capture first (`withdraws_the_capture`).
    """
    pending = _pending_of(state, agent_result)
    if not unread or pending is None:
        return withdraws_the_capture(gh, issue, state, agent_result)
    state.withheld = True
    log.warning(
        "issue=#%d could not take the reading the captured report of agent invocation %d/%s is published on; "
        "keeping the capture and writing nothing, for the recovery to read it again on a later tick",
        issue.number, pending.invocation.ordinal, pending.invocation.nonce,
    )
    return False


def pending_source(state: _pinned_state.PinnedState, agent_result: AgentResult) -> str:
    """The commit the pending capture `state` carries of `agent_result`'s very process reports on; "" for none.

    The head that run left, read as it returned: a disposition behind the
    capture answers on it rather than on a second reading of the checkout.
    """
    pending = _pending_of(state, agent_result)
    return "" if pending is None else pending.run.source_sha


def captured_source(state: _pinned_state.PinnedState) -> str:
    """The commit the report this issue still owes a pull request was captured over; "" where no capture names one.

    Read off the handed-off capture, or the one a pending or retired capture
    carries, while its report is still owed (`completion_state.source_owed`).
    """
    handoff = getattr(_completion_state.read(state), "standing_handoff", None)
    return handoff.source_sha if _completion_state.source_owed(state, handoff) else ""


def _staged_moves(state: _pinned_state.PinnedState) -> tuple:
    """Every field staged with a value since the comment was last read or written, as `(field, value)` pairs.

    What a recovery of the capture would settle again, written in the
    transfer's own commit so it lands with the handoff or not at all.
    """
    synced = {} if state.synced is None else json.loads(state.synced)
    return tuple(
        (field, staged) for field, staged in state.state_data.items()
        if _commit_models.spelled(state.state_data, field) != _commit_models.spelled(synced, field)
    )


def _pending_of(state: _pinned_state.PinnedState, agent_result: AgentResult) -> _records.CompletionCapture | None:
    """The pending capture `state` carries of the very process `agent_result` came from, or None."""
    captured = _completion_state.read(state)
    if not isinstance(captured, _records.CompletionCapture) or agent_result.invocation is None:
        return None
    return captured if captured.invocation == agent_result.invocation else None
