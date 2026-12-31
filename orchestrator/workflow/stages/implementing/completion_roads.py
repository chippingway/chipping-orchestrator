# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a report-producing implementing road freezes before its launch, and the capture an attempt on it earns.

A road is frozen before the launch (`CompletionRoad`) -- the route, the label
its report is recorded under, the requirements the run is handed, the input its
prompt delivers, and the checkout it runs in -- because none of that can be told
afterwards from what the run left: the thread may have moved on, and the
checkout is the run's own output. The first implementation, a human reply's
resume, and an operator's `/orchestrator continue` retry are built here; a
caller on another road freezes one of the same shape. What each delivers is in
`docs/state-machine.md#_handle_implementing-label-workflowimplementing`.
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, replace
from pathlib import Path

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.git.verification import probes as _probes
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    completion_checkpoint as _checkpoint,
    completion_records as _records,
    completion_routes as _routes,
    delivery_records as _delivery_records,
    delivery_settlement as _delivery_settlement,
    prompt_inputs as _inputs,
    prompt_notes as _prompt_notes,
    thread_delivery as _thread_delivery,
)
from orchestrator.workflow.stages.implementing import (
    resume_batch as _resume_batch,
    session_read as _session_read,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

# The roads whose every attempt ends on the task snapshot request: the first
# implementation and the resumes that continue it.
_ASKING = frozenset((_routes.CompletionRoute.IMPLEMENTATION, _routes.CompletionRoute.RESUME))


@dataclass(frozen=True)
class RoadCheckout:
    """The checkout a road's run is launched in: its path, the branch it is on, and its head as the launch begins."""

    worktree: Path
    branch: str
    before_sha: str


@dataclass(frozen=True)
class Attempt:
    """One actual attempt the coordinator made: what it returned, and what it ran as.

    `command` is the full developer command it ran under, `prompt` the text
    and requirements revision it was handed, and `resumed` the conversation
    the coordinated run resumed. An attempt that opened a fresh conversation
    and a continuation of that conversation both carry None.
    """

    agent_result: AgentResult
    command: str
    prompt: _inputs.DeveloperPrompt
    resumed: str | None


@dataclass(frozen=True)
class CompletionRoad:
    """What one report-producing road froze before its launch, and the checkout it launched in."""

    handoff: _records.CompletionHandoff
    checkout: RoadCheckout

    def asked(self, prompt: _inputs.DeveloperPrompt) -> _inputs.DeveloperPrompt:
        """`prompt` as this road hands it to an attempt, ending on the analytics requests it earns.

        One on a road in `_ASKING` carries the task snapshot request, and one
        delivering a change request (`DeveloperPrompt.findings`) ends on the
        score request.
        """
        text = prompt.text
        if self.handoff.route in _ASKING:
            text = f"{text}\n\n{_prompt_notes._TASK_SNAPSHOT_NOTE}"
        if prompt.findings is not None:
            text = f"{text}\n\n{_prompt_notes._finding_assessments_note(prompt.findings.count)}"
        return replace(prompt, text=text)

    def captures(
        self, gh: _client.GitHubClient, issue: Issue, state: _pinned_state.PinnedState, attempt: Attempt,
    ) -> bool:
        """Capture `attempt`'s return where it earns one; whether the tick is held for that capture.

        Asked once the attempt's own hold is decided, held or not (`developer_run`), so that decision stands
        whatever a later fetch sees. An attempt whose outcome earns none costs no read; one that earns it is
        captured at the head its road reads it as having left (`source`), beside the conversation the tick still
        pins as it returns -- what the launch itself left of the pin, which a recovery repeats. Held where the
        capture left the state withheld -- sent and never confirmed, or answered over a comment that moved. A
        capture refused for its report or for room records and holds nothing, so the disposition's own recording
        answers that report.
        """
        handoff = self.handoff
        eligible = _routes.eligible_outcome(
            attempt.agent_result, handoff.route, handoff.origin, handed=bool(handoff.frozen),
        )
        if not isinstance(eligible, _routes.CapturedOutcome):
            return False
        source = self.source(attempt.agent_result)
        if source is None:
            return False
        completion = _checkpoint.captured(attempt.agent_result, handoff, _records.CompletionRun(
            command=attempt.command,
            prompt_revision=hashlib.sha256(attempt.prompt.text.encode()).hexdigest(),
            worktree=str(self.checkout.worktree),
            branch=self.checkout.branch,
            before_sha=self.checkout.before_sha,
            source_sha=source,
            resumed=attempt.resumed,
            pinned=_session_read._pinned_session_id(state),
        ))
        if isinstance(completion, _records.CompletionCapture):
            outcome = _checkpoint.capture(gh, issue, state, completion)
            log.info(
                "issue=#%d capturing the completion of agent invocation %d/%s on the %s road came to %s",
                issue.number, completion.invocation.ordinal, completion.invocation.nonce,
                handoff.route, outcome.status.value,
            )
        return state.withheld

    def source(self, agent_result: AgentResult) -> str | None:
        """The head `agent_result`'s report is about, read as it returns: "" unread, None where none qualifies.

        Every road here takes the head the run left, whatever it is, and
        leaves what that head means to its own disposition. A road whose
        contract asks more of the checkout a run returns over answers None
        where that was not met (`validating/refresh_road`).
        """
        return _probes._head_sha(self.checkout.worktree)


def implementation_road(
    state: _pinned_state.PinnedState,
    delivered: _delivery_records.PromptDeliverySnapshot,
    checkout: RoadCheckout,
) -> CompletionRoad:
    """The first implementation's road, frozen over the thread `delivered` is the prompt's record of.

    Its delivered input is the stretch that prompt quoted, and -- where the
    requirements it was handed are not the baseline the issue records -- the
    settlement of that edit (`drift._settle_edit_on_the_spawn`).
    """
    revision = delivered.requirements_revision or ""
    owed = revision != state.get(_pinned_keys.USER_CONTENT_HASH)
    return CompletionRoad(_records.CompletionHandoff(
        route=_routes.CompletionRoute.IMPLEMENTATION,
        origin=_state._REPORT_ROUTE,
        requirements_revision=revision,
        watermarks=_delivery_settlement.consumed_pairs(delivered, state) if owed else (),
        delivered=_thread_delivery.DeliveredThread.quoted(delivered).recorded(),
    ), checkout)


def reply_road(batch: _resume_batch._ReplyBatch, checkout: RoadCheckout) -> CompletionRoad:
    """A human reply's resume, frozen over the one read its batch was cut from: it settles the batch it delivers."""
    return CompletionRoad(_records.CompletionHandoff(
        route=_routes.CompletionRoute.RESUME,
        origin=_state._REPORT_ROUTE,
        requirements_revision=batch.regrounding.requirements_revision,
        watermarks=_delivery_settlement.consumed_pairs(batch.delivery, batch.state),
    ), checkout)


def retry_road(batch: _resume_batch._ReplyBatch, checkout: RoadCheckout) -> CompletionRoad:
    """An operator's `/orchestrator continue` retry, frozen over its batch: it consumes the commands it answered.

    The retry prompt names no requirements, so the baseline the issue records is
    the road's, a fresh conversation the retry rotates into included.
    """
    consumed = max(seen.id for seen in batch.comments)
    baseline = batch.state.get(_pinned_keys.USER_CONTENT_HASH)
    return CompletionRoad(_records.CompletionHandoff(
        route=_routes.CompletionRoute.RESUME,
        origin=_state._REPORT_ROUTE,
        requirements_revision=baseline if isinstance(baseline, str) else "",
        watermarks=((_pinned_keys.LAST_ACTION_COMMENT_ID, consumed),),
    ), checkout)
