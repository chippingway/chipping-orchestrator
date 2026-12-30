# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Capture one developer completion on its issue and retire it, each in one guarded commit, and read it back.

`captured` builds the capture of one returned run and writes nothing.
`capture` and `retire` own the capture's field alone, so what else the caller
staged is its road's to write. A report is refused rather than cut to fit.

What a capture holds, when one gives way to another, how its room is measured,
and what each answer leaves the caller are "Pinned state" at
`docs/state-machine.md#pinned-state`.
"""
from __future__ import annotations

from dataclasses import replace
from functools import partial

from github.Issue import Issue

from orchestrator.agents.models import AgentInvocation, AgentResult
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    completion_commits as _commits,
    completion_handoff as _handoff,
    completion_records as _records,
    completion_routes as _routes,
    completion_spelling as _spelling,
    completion_state as _state,
    pinned_commit as _pinned_commit,
    pinned_commit_models as _commit_models,
)
from orchestrator.workflow.engine.completion_evidence import DecidedOn
from orchestrator.workflow.engine.report_outcome_models import _ReadyReport, _ReportRefusal, _VerifiedReport
from orchestrator.workflow.engine.report_record_values import RecordRefusal, report_text_refusal
from orchestrator.workflow.engine.report_records import DELIVERED_REPORT, PENDING_REPORT

# What every write here owns, and what it is decided on at least: the capture,
# the cycle, and the delivery and transaction a handed-off capture may still be
# owed to.
_OWNED = (_pinned_keys.DEVELOPER_COMPLETION,)

_DECIDED_ON = (*_commits.DECIDED_ON, DELIVERED_REPORT, PENDING_REPORT)

# The stage a capture holding its report is at, and the reason no pending one is retired for.
_PENDING = _records.CaptureStage.PENDING
_SETTLED = _records.RetirementReason.SETTLED


def captured(
    agent_result: AgentResult, handoff: _records.CompletionHandoff, run: _records.CompletionRun,
) -> _records.CompletionCapture | _routes.Ineligible | _ReportRefusal:
    """The capture `agent_result` earns on the road `handoff` froze, having run as `run`; or why it earns none.

    The session is the one the result returned, and the accounting what the
    tracked spawn's checkpoint left on it: unresolved where it marked the
    result `unaccounted`, nothing owed where no usage was parsed, and settled
    otherwise.
    """
    handed = bool(handoff.frozen)
    outcome = _routes.eligible_outcome(agent_result, handoff.route, handoff.origin, handed=handed)
    if not isinstance(outcome, (_ReadyReport, _VerifiedReport)):
        return outcome
    accounting = _records.CaptureAccounting.SETTLED
    if agent_result.unaccounted:
        accounting = _records.CaptureAccounting.UNRESOLVED
    elif agent_result.usage is None:
        accounting = _records.CaptureAccounting.NOTHING_OWED
    return _records.CompletionCapture(
        invocation=agent_result.invocation,
        handoff=handoff,
        run=run,
        outcome=outcome,
        accounting=accounting,
        session_id=agent_result.session_id,
    )


def capture(
    gh: GitHubClient, issue: Issue, state: PinnedState, completion: _records.CompletionCapture,
) -> _commits.CheckpointOutcome:
    """Land `completion` as `issue`'s pending capture over the comment `state` names, or say why not.

    LANDED is this call's commit and STANDING an earlier one of the same
    invocation read back; either way the capture is laid onto `state` as the
    comment's. An edit sent and never confirmed withholds `state`, and only a
    read-back says whether it landed.
    """
    commit = _commits.CompletionCommit(gh, issue, state, completion.invocation)
    fresh = commit.fresh()
    if isinstance(fresh, _commits.CheckpointOutcome):
        return fresh
    standing = _state.read(fresh)
    if standing is not None and standing.invocation == completion.invocation:
        return _handoff.confirmed(commit, fresh, standing.stage)
    refused = _unrecordable(completion) or _refusal(fresh, standing, completion.invocation)
    if refused is not None:
        return commit.refused(refused)
    carrying = replace(completion, supersedes=_handoff.carried(fresh, standing))
    return _lands(commit, fresh, carrying, partial(
        _handoff.admits_the_capture, captured=carrying, issue_number=issue.number,
    ))


def read_back(
    gh: GitHubClient, issue: Issue, state: PinnedState, invocation: AgentInvocation,
) -> _commits.CheckpointOutcome:
    """The stage `issue`'s record carries for `invocation`'s capture, read afresh; nothing is sent.

    STANDING with the stage, or with None where the admitted record carries
    no capture of this invocation -- the supported absence, or another
    invocation's capture. What the field holds is laid onto `state` as the
    comment's. A comment that will not read, is not admitted, or names
    another record or cycle, and a capture or cycle nobody can read, are refused: none
    of them says whether a write landed.
    """
    commit = _commits.CompletionCommit(gh, issue, state, invocation)
    fresh = commit.fresh()
    if isinstance(fresh, _commits.CheckpointOutcome):
        return fresh
    standing = _state.read(fresh)
    if standing is None or standing.invocation != invocation:
        return commit.standing(fresh, None)
    return _handoff.confirmed(commit, fresh, standing.stage)


def retire(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    invocation: AgentInvocation,
    reason: _records.RetirementReason,
) -> _commits.CheckpointOutcome:
    """Retire `invocation`'s capture for `reason`, keeping which invocation it was.

    A pending capture is retired only as INVALIDATED; a handed-off one
    either way, once it is owed to no delivery or transaction
    (`completion_state.source_owed`). One already retired is STANDING.

    An invalidation is decided on the whole reading `state` last synced with:
    refused (EVIDENCE_MOVED) where the comment read afresh still carries the
    capture unretired but no longer reads as it, and held to it whole by its
    commit (`completion_evidence.DecidedOn`).
    """
    commit = _commits.CompletionCommit(gh, issue, state, invocation)
    fresh = commit.fresh()
    if isinstance(fresh, _commits.CheckpointOutcome):
        return fresh
    standing = _state.read(fresh)
    if standing is None or standing.invocation != invocation:
        return commit.refused(_commits.CheckpointRefusal.ABSENT)
    if standing.stage is _records.CaptureStage.RETIRED:
        return _handoff.confirmed(commit, fresh, standing.stage)
    refused = _refusal(fresh, standing, invocation, reason, state)
    if refused is not None:
        return commit.refused(refused)
    invalidated = reason is _records.RetirementReason.INVALIDATED
    return _lands(
        commit,
        fresh,
        _records.ResolvedCapture(
            invocation=invocation,
            stage=_records.CaptureStage.RETIRED,
            reason=reason,
            supersedes=_handoff.carried(fresh, standing),
        ),
        DecidedOn.over(fresh) if invalidated else None,
        decided_on=tuple(fresh.state_data) if invalidated else (),
    )


def _lands(
    commit: _commits.CompletionCommit,
    fresh: PinnedState,
    record: _records.CompletionCapture | _records.ResolvedCapture,
    admits: _commit_models.Admits | None = None,
    decided_on: tuple[str, ...] = (),
) -> _commits.CheckpointOutcome:
    """Commit `record` as the capture over `fresh`, owning that field alone, decided on `_DECIDED_ON` and more."""
    prerequisites = (*_DECIDED_ON, *decided_on)
    guard = _commit_models.PinnedCommit.capture(fresh, prerequisites=prerequisites, owned=_OWNED, admits=admits)
    staged = {**fresh.state_data, _pinned_keys.DEVELOPER_COMPLETION: _spelling.spelled(record)}
    landed = _pinned_commit.commit(commit.gh, commit.issue, guard, staged)
    return commit.landed(landed, record.stage, fresh)


def _refusal(
    fresh: PinnedState,
    standing: _records.CompletionCapture | _records.ResolvedCapture | None,
    invocation: AgentInvocation,
    reason: _records.RetirementReason | None = None,
    caller: PinnedState | None = None,
) -> _commits.CheckpointRefusal | None:
    """Why the capture `standing` is may not give way, over `fresh`; None where it may.

    `standing` gives way to a capture of `invocation` (`reason` None) only
    where it is none, or an earlier charge's resolved one: a pending capture
    is unresolved, and a resolved one of the same or a later charge is no
    older than this return. A retirement for `reason` takes a pending capture only
    as INVALIDATED. A handoff still owed (`completion_state.source_owed`) is not
    retired, and is replaced only where the
    later one carries it (`completion_handoff.carried`). An invalidation is refused
    where `fresh` no longer reads as the `caller`'s reading it was decided on.
    """
    if standing is None:
        return None
    invalidated = reason is _records.RetirementReason.INVALIDATED and caller is not None
    owed = (
        _state.source_owed(fresh, standing.standing_handoff)
        and _handoff.carried(fresh, standing) is None
        if reason is None
        else _state.source_owed(fresh, standing)
    )
    refusals = (
        (invalidated and _commits._stale(fresh, caller), _commits.CheckpointRefusal.EVIDENCE_MOVED),
        (reason is None and standing.stage is _PENDING, _commits.CheckpointRefusal.UNRESOLVED),
        (reason is None and standing.invocation.ordinal >= invocation.ordinal, _commits.CheckpointRefusal.SUPERSEDED),
        (reason is _SETTLED and standing.stage is _PENDING, _commits.CheckpointRefusal.NOT_HANDED_OFF),
        (owed, _commits.CheckpointRefusal.UNBOUND),
    )
    return next((refusal for refused, refusal in refusals if refused), None)


def _unrecordable(completion: _records.CompletionCapture) -> RecordRefusal | None:
    """Why `completion` could not be recorded on any comment, or None.

    A READY report is held to the report records' own reading, so a report
    quoting a receipt marker or past its ceiling is refused with that reason;
    anything else that would not read back as this very capture is an
    invalid record.
    """
    if isinstance(completion.outcome, _ReadyReport):
        refused = report_text_refusal(completion.outcome.report)
        if refused is not None:
            return refused
    if _spelling.read_record(_spelling.spelled(completion)) != completion:
        return RecordRefusal.INVALID_RECORD
    return None
