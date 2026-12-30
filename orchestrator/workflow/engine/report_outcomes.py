# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read a developer report outcome, and only out of a run that completed.

A run that did not complete answers with a refusal of its own, whatever its
message says, and hands no attachment to observation. Which runs those are, and
what one framing of a return decides, are in
`docs/workflow.md#developer-report-contract-in-developer-prompts`.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields

from orchestrator.agents import provider_failures as _provider_failures
from orchestrator.agents.models import AgentResult
from orchestrator.observability.analytics.observations.attachments import AttachmentLines
from orchestrator.workflow.engine import (
    developer_reply,
    report_outcome_models as _models,
)

# The refusals of the run itself rather than of its message: no process produced the
# result at all, or the one that did never got to the end of its own run. Each
# is a failure answered elsewhere, and none of them is a developer declining to
# report.
INCOMPLETE_RUNS = frozenset((
    _models._ReportRefusal.NOT_INVOKED,
    _models._ReportRefusal.INTERRUPTED,
    _models._ReportRefusal.TIMED_OUT,
    _models._ReportRefusal.PROVIDER_FAILURE,
    _models._ReportRefusal.NONZERO_EXIT,
))


def _run_refusal(agent_result: AgentResult) -> _models._ReportRefusal | None:
    """The first shortfall of the run itself, before its message can earn a report."""
    shortfalls = (
        (not agent_result.invoked, _models._ReportRefusal.NOT_INVOKED),
        (agent_result.interrupted, _models._ReportRefusal.INTERRUPTED),
        (agent_result.timed_out, _models._ReportRefusal.TIMED_OUT),
        (
            _provider_failures.is_transient_provider_failure(agent_result),
            _models._ReportRefusal.PROVIDER_FAILURE,
        ),
        (agent_result.exit_code != 0, _models._ReportRefusal.NONZERO_EXIT),
    )
    return next(
        (shortfall for fell_short, shortfall in shortfalls if fell_short), None,
    )


@dataclass(kw_only=True)
class DeveloperResult(AgentResult):
    """A run with its public reply and the outcome of the original framing.

    A copy that keeps the public text retains that framing, and one with a new
    message is framed afresh. The run's own shortfall is read as each is built.
    """

    reply: _models.PublicReport
    refusal: _models._ReportRefusal | None = field(init=False)

    def __post_init__(self) -> None:
        if self.last_message != self.reply.text:
            self.reply = developer_reply.read_return(self.last_message or "", None)[0]
            self.last_message = self.reply.text
        self.refusal = _run_refusal(self)

    @property
    def report_outcome(self) -> _models._ReportOutcome:
        return self.refusal or self.reply.outcome

    @property
    def outcome_name(self) -> str:
        """The spelling recorded with this observation."""
        outcome = self.report_outcome
        if isinstance(outcome, _models._ReadyReport):
            return "ready"
        if isinstance(outcome, _models._VerifiedReport):
            return "verified"
        return outcome.value


def public_run(agent_result: AgentResult) -> tuple[DeveloperResult, AttachmentLines | None]:
    """Frame a backend return once. A public result has already handed off its attachment.

    The public result keeps no original spelling: that text still holds what
    was withheld from it.
    """
    if isinstance(agent_result, DeveloperResult):
        return agent_result, None
    reply, attachment = developer_reply.read_return(agent_result.last_message or "", agent_result.original_message)
    backend = {attribute.name: getattr(agent_result, attribute.name) for attribute in fields(AgentResult)}
    backend.update(last_message=reply.text, original_message=None)
    run = DeveloperResult(**backend, reply=reply)
    return run, attachment if run.refusal is None else None


def _report_outcome_of_run(agent_result: AgentResult) -> _models._ReportOutcome:
    """The outcome a developer return retains, or a standalone result's, its run's refusal first."""
    if isinstance(agent_result, DeveloperResult):
        return agent_result.report_outcome
    return _run_refusal(agent_result) or _parse_report_outcome(agent_result.last_message)


def _finished_on_a_report(agent_result: AgentResult) -> bool:
    """Whether this run finished on one of the two report outcomes."""
    return not isinstance(
        _report_outcome_of_run(agent_result), _models._ReportRefusal,
    )


def _reached_for_a_report(agent_result: AgentResult) -> bool:
    """Whether a completed run's message used the report contract at all.

    True for the two outcomes, and for a message that reached for the
    markers and MISSED, so a reply carrying both a report marker and an
    acknowledgement is one broken contract, not an `ACK:`. False for a run that
    did not COMPLETE, and for a completed reply that never used the contract.
    """
    outcome = _report_outcome_of_run(agent_result)
    if not isinstance(outcome, _models._ReportRefusal):
        return True
    return outcome is _models._ReportRefusal.MALFORMED


def _parse_report_outcome(last_message: str) -> _models._ReportOutcome:
    """The report outcome a completed run's `last_message` closes with, as `developer_reply` frames it."""
    return developer_reply.read_return(last_message or "", None)[0].outcome
