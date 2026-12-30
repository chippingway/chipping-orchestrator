# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which developer roads may leave a captured completion, and which of their returns qualify.

The road is named by the caller that knows it (`CompletionRoute`) and never
inferred from the agent role, the backend, or an exit code; its contract
(`CONTRACTS`) says what its captured report has to be. Which stage takes each
road, and what it freezes, is "Pinned state" at
`docs/state-machine.md#pinned-state`.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from orchestrator.agents.models import AgentResult
from orchestrator.workflow.engine import report_outcome_models as _outcome_models, report_outcomes as _outcomes
from orchestrator.workflow.state import WorkflowLabel


class CompletionRoute(StrEnum):
    """The developer roads whose report a completion may carry."""

    # The first implementation of an issue.
    IMPLEMENTATION = "implementation"
    # A human reply or `/orchestrator continue` resuming that implementation.
    RESUME = "resume"
    # The fix a reviewer's CHANGES_REQUESTED verdict handed the developer.
    REQUESTED_CHANGES = "requested_changes"
    # A fix round answering a pull request's human feedback.
    PR_FEEDBACK = "pr_feedback"
    # A resume a requirements edit bought, or one of the replies that remain its
    # continuation (`stages/implementing/drift_road`).
    REQUIREMENTS_DRIFT = "requirements_drift"
    # The fresh report of a head this orchestrator rewrote the pull request onto.
    REPORT_REFRESH = "report_refresh"
    # The developer revision a human's guidance bought under a late adjudication.
    LATE_REVISION = "late_revision"


class Ineligible(StrEnum):
    """Why a completed developer return earns no capture, beside the outcome owner's own refusals."""

    # The label the caller names is not one this road records its report under.
    OFF_ROUTE = "off_route"
    # The road answers a frozen handoff, and the caller froze none.
    UNHANDED = "unhanded"
    # The backend recorded unfinished tool steps or a terminal failure.
    INCOMPLETE = "incomplete"
    # A verification on a road only a fresh READY report pays.
    STALE_VERIFICATION = "stale_verification"
    # No tracked spawn identified the process this result came from.
    UNIDENTIFIED = "unidentified"


@dataclass(frozen=True)
class RouteContract:
    """What one road's captured report has to be.

    `labels` are the workflow labels a report on the road is recorded under;
    `verified` is whether a verification pays it; `handed` is whether it
    answers a handoff its caller froze before the launch; `settles_input` is
    whether the road settles the input its run was handed for itself, so the
    report its capture becomes carries none of it, for the reason
    `stages/implementing/drift_road` gives; and
    `stretches` is how many delivered stretches its capture may freeze -- the
    issue thread's, and on a two-surface prompt the pull request
    conversation's beside it (`completion_frozen.delivered_stretch`).
    """

    labels: frozenset[WorkflowLabel]
    verified: bool = True
    handed: bool = False
    settles_input: bool = False
    stretches: int = 1

    def holds(self, delivered: tuple) -> bool:
        """Whether a capture on this road may carry the delivered stretches `delivered`, two ends to each."""
        return len(delivered) <= _ENDS_PER_STRETCH * self.stretches


# The two ends each delivered stretch is spelled as.
_ENDS_PER_STRETCH = 2

_IMPLEMENTING = frozenset((WorkflowLabel.IMPLEMENTING,))

_FIXING = frozenset((WorkflowLabel.FIXING,))

CONTRACTS = MappingProxyType({
    CompletionRoute.IMPLEMENTATION: RouteContract(_IMPLEMENTING),
    CompletionRoute.RESUME: RouteContract(_IMPLEMENTING),
    CompletionRoute.REQUESTED_CHANGES: RouteContract(_FIXING, handed=True),
    CompletionRoute.PR_FEEDBACK: RouteContract(_FIXING, handed=True),
    CompletionRoute.REQUIREMENTS_DRIFT: RouteContract(frozenset((
        WorkflowLabel.IMPLEMENTING, WorkflowLabel.VALIDATING,
        WorkflowLabel.IN_REVIEW, WorkflowLabel.RESOLVING_CONFLICT,
    )), settles_input=True, stretches=2),
    CompletionRoute.REPORT_REFRESH: RouteContract(frozenset((WorkflowLabel.VALIDATING,)), verified=False),
    CompletionRoute.LATE_REVISION: RouteContract(frozenset((WorkflowLabel.DECOMPOSING,)), settles_input=True),
})

# What a return that qualifies carries.
CapturedOutcome = _outcome_models._ReadyReport | _outcome_models._VerifiedReport


def refused_by_contract(
    route: CompletionRoute, origin: WorkflowLabel, *, verified: bool, handed: bool,
) -> Ineligible | None:
    """Why `route`'s contract refuses a report recorded under `origin`, or None.

    Asked of a return before it is captured and of a capture read back alike,
    so a record the capture would have refused reads back as damage rather
    than as a road it may take. `verified` is whether the report is a
    verification, and `handed` whether its caller froze a handoff.
    """
    contract = CONTRACTS[route]
    if origin not in contract.labels:
        return Ineligible.OFF_ROUTE
    if contract.handed and not handed:
        return Ineligible.UNHANDED
    if verified and not contract.verified:
        return Ineligible.STALE_VERIFICATION
    return None


def eligible_outcome(
    agent_result: AgentResult, route: CompletionRoute, origin: WorkflowLabel, *, handed: bool,
) -> CapturedOutcome | Ineligible | _outcome_models._ReportRefusal:
    """The report outcome `agent_result` may be captured with on `route`, or why it may not.

    The run is judged before its road, and its message by the outcome owner:
    a refusal of that reader's is answered as it gave it. An incomplete run is
    refused whatever outcome its message parsed to, and an outcome is answered
    only where the road's contract takes it and an identity names the process,
    without which nothing could bind the capture to its invocation.
    """
    outcome = _outcomes._report_outcome_of_run(agent_result)
    if isinstance(outcome, _outcome_models._ReportRefusal):
        return outcome
    if agent_result.unfinished_steps or agent_result.terminal_failure is not None:
        return Ineligible.INCOMPLETE
    refusal = refused_by_contract(
        route, origin, verified=isinstance(outcome, _outcome_models._VerifiedReport), handed=handed,
    )
    if refusal is not None:
        return refusal
    if agent_result.invocation is None:
        return Ineligible.UNIDENTIFIED
    return outcome
