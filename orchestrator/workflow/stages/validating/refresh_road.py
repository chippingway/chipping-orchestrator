# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a rewritten head's report refresh freezes before its developer is launched, and which return it captures.

What the handoff freezes is `FROZEN`, or `LINEAGE` for a refresh entered over a
proved approval squash or final docs pass (`road`). What a frozen record moved
since proves about the capture is in `docs/state-machine.md#pinned-state`
("The captured-completion recovery").

The road's contract asks more of a return than a report outcome
(`RefreshRoad.source`). The run was asked for a report of the rewritten head
and nothing else, so only one that left the checkout clean on that head, with
no account quota stopping it, completed it. That is read as the run returns, and a
refusal there stands as the refresh's own disposition's (`RefreshRoad.returned_over`),
so a checkout cleaned or reset meanwhile makes no other return a refresh. What the road
captures, and how the capture is finished, is in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from orchestrator.agents.models import AgentResult
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    completion_frozen as _frozen,
    completion_records as _records,
    completion_routes as _routes,
    report_records as _report_records,
    report_rewrite_debt as _rewrite_debt,
    verification_records as _evidence_records,
)
from orchestrator.workflow.stages.implementing import session_read as _session_read
from orchestrator.workflow.stages.implementing.completion_roads import CompletionRoad, RoadCheckout
from orchestrator.workflow.stages.validating import (
    report_refresh_models as _models,
    report_refresh_outcomes as _outcomes,
)
from orchestrator.workflow.state import WorkflowLabel

# What every refresh's handoff is frozen over.
FROZEN = (
    _pinned_keys.PR_NUMBER,
    _rewrite_debt.REWRITE_DEBT,
    _frozen.PUBLISHED_COMMIT,
    _frozen.PUBLISHED_LEASE,
    _frozen.PUBLISHED_PULL_REQUEST,
    _report_records.CURRENT_REPORT,
    _report_records.REPORT_HANDOFF,
)

# What a refresh entered over a proved lineage freezes: the squash's carry and the docs pass's completion as well.
LINEAGE = (
    *FROZEN,
    _pinned_keys.VERIFICATION_EVIDENCE_PENDING,
    _evidence_records.CURRENT_EVIDENCE,
    _evidence_records.EVIDENCE_HISTORY,
    _pinned_keys.DOCS_FINAL_PROVENANCE,
)


@dataclass(frozen=True)
class RefreshRoad(CompletionRoad):
    """The refresh's road: a return is captured only where the run completed what the refresh asked of it.

    `returned` is the checkout each attempt was read as when it returned, by
    the invocation it came from -- "" clean on the rewritten head, why not
    otherwise, None where nobody could read it -- which the refresh's own
    disposition answers on (`returned_over`).
    """

    returned: dict = field(default_factory=dict, compare=False)

    def source(self, agent_result: AgentResult) -> str | None:
        """The rewritten head, where no quota stopped the run and it left the checkout clean on that head; else None.

        The checkout reading is kept as the attempt's (`returned_over`), and
        one nobody could take earns no capture.
        """
        if _session_read._is_session_limit(agent_result):
            return None
        head = self.checkout.before_sha
        refusal = _outcomes._checkout_refusal(self.checkout.worktree, head)
        self.returned[agent_result.invocation] = refusal
        return head if refusal == "" else None

    def returned_over(self, agent_result: AgentResult) -> str | None:
        """Why the checkout `agent_result` returned over refuses the refresh, as read then; "" where nothing did.

        None where nobody could read it, and "" too where no reading was taken of that
        attempt -- a return no report outcome qualified, or a quota stop -- which leaves its
        disposition to read the checkout itself.
        """
        return self.returned.get(agent_result.invocation, "")


def road(refresh: _models._ReportRefresh, worktree: Path) -> RefreshRoad:
    """The road `refresh`'s run is launched on in `worktree`, frozen over the comment as the refresh was entered on it.

    The branch is the debt's, which the refresh holds to the one the issue
    pins, and the head the run begins on is the rewritten head the checkout
    was proved to stand on.
    """
    handoff = _records.CompletionHandoff(
        route=_routes.CompletionRoute.REPORT_REFRESH,
        origin=WorkflowLabel.VALIDATING,
        requirements_revision=refresh.requirements,
        frozen=_frozen.frozen_over_the_comment(refresh.state, LINEAGE if refresh.approved else FROZEN),
    )
    return RefreshRoad(handoff, RoadCheckout(worktree, refresh.debt.branch, refresh.head))


def entered_over_a_lineage(capture: _records.CompletionCapture) -> bool:
    """Whether `capture`'s refresh was entered over a proved approval squash or final docs pass: it froze `LINEAGE`."""
    return set(LINEAGE) <= dict(capture.handoff.frozen).keys()
