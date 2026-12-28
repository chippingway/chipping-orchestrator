# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read a developer report outcome, and only out of a run that completed.

`public_run` frames each developer return for disposition and sets a completed
run's attachment aside for observation. A run that never started, was interrupted,
timed out, was refused by its provider, or exited nonzero gets a public message
for notices and a refusal determined by the run itself. Only a completed run
can earn a report from its message. `_report_outcome_of_run` gives stages the
outcome retained on the workflow's DeveloperResult.
`_parse_report_outcome` is the message half alone, and `_finished_on_a_report`
is that same reading asked as a yes/no by a stage whose other replies are
ordinary answers rather than a contract broken. `_reached_for_a_report` is the
wider question beside it -- did this message use the contract at all, well or
badly -- for the caller whose other readers must not take a reply that reached
for it and missed as one of their own.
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

# The refusals that are not a contract violation: no process produced the
# result at all, or the one that did never got to the end of its own run. Each
# is a failure answered elsewhere, and none of them is a developer declining to
# report, so the delivery (`report_delivery`) returns early on them, recording and
# parking nothing.
# Public for the implementing stage, which remembers which commit such a run
# left, since its own recovery of that commit later is owed no report either.
# The recovery of a handed change request parks a commit such a run may have
# left for the report it owes only where its branch reading returned and found
# that commit missing from the pull request (`report_delivery.parks_the_unreported_work`).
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

    Copies that keep the public text retain that framing. A new message has its
    own grammar, and changing the run status always rechecks eligibility.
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
    """The outcome retained on a developer return, or the same reading for a standalone result."""
    if isinstance(agent_result, DeveloperResult):
        return agent_result.report_outcome
    return _run_refusal(agent_result) or _parse_report_outcome(agent_result.last_message)


def _finished_on_a_report(agent_result: AgentResult) -> bool:
    """Whether this run finished on one of the two report outcomes.

    What it separates is which road a run's disposition belongs on, for the
    routes where a reply carrying NO report is an ordinary answer rather than
    a contract broken. A fix round is exactly that: its `ACK:`, its question,
    its timeout are each a road the stage already has, so the stage settles
    what it delivered on every one of them -- and on a run that really did
    write a report it settles nothing, because that report is a publication
    this tick cannot guarantee and the feedback it answers may not be
    recorded as read until it lands.
    """
    return not isinstance(
        _report_outcome_of_run(agent_result), _models._ReportRefusal,
    )


def _reached_for_a_report(agent_result: AgentResult) -> bool:
    """Whether a completed run's message used the report contract at all.

    True for the two outcomes, and true for a message that reached for the
    markers and MISSED -- an unclosed block, text after the outcome, a stray
    marker line, a marker that may render as code, an `ACK:` beside it.

    What it is for is the caller whose other readers would otherwise take such
    a message as something it is not. A reply carrying both a report marker and
    an acknowledgement is one broken contract, not two answers: read as the
    acknowledgement alone it would hand a pull request back to review over work
    whose report nothing carries, which is the reading the report contract
    exists to prevent. Asked here, that reply reaches no fast path and is left
    for a human like every other reply this workflow cannot act on.

    A run that did not COMPLETE is False, and so is a completed reply that
    never used the contract -- a question, a disagreement, an ordinary `ACK:`.
    Neither reached for anything, so neither is a contract to hold anybody to.
    """
    outcome = _report_outcome_of_run(agent_result)
    if not isinstance(outcome, _models._ReportRefusal):
        return True
    return outcome is _models._ReportRefusal.MALFORMED


def _parse_report_outcome(last_message: str) -> _models._ReportOutcome:
    """The report outcome a completed run's `last_message` closes with.

    `NO_MARKER` when no line opens on the prefix, so the caller's own readers
    decide what the reply is; `MALFORMED` when one does but the message is not
    exactly one well-formed outcome outside any code block with nothing after
    it and no `ACK:` beside it.
    """
    return developer_reply.read_return(last_message or "", None)[0].outcome
