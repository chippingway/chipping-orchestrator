# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Prepare a fresh developer launch after a stale or overflowed session.

What the drop records for a launch owed exactly once is in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from github.GithubException import GithubException
from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.workflow.engine import (
    delivery_records as _delivery_records,
    observations as _observations,
    pinned_commit as _pinned_commit,
    pinned_commit_models as _commit_models,
    prompt_context as _prompt_context,
    run_ledger as _run_ledger,
    run_ledger_values as _ledger,
)
from orchestrator.workflow.stages.implementing import (
    models as _models,
    session as _session,
    session_retirement as _retirement,
    state as _state,
)
from orchestrator.workflow.stages.implementing.resume_request import _DevResumeRequest

log = logging.getLogger("orchestrator.workflow")

_SESSION_PINS = frozenset((_state._DEV_SESSION_ID, _state._DEV_RESUME_COUNT, _state._SILENT_PARK_COUNT))


@dataclass
class FreshRetry:
    """The replacement after a failed resume, over the requirements the request froze.

    A request that froze none is read off the issue that attempt's pause guard
    fetched.
    """

    request: _DevResumeRequest
    issue_after_run: Issue | None = None

    def observe(self, issue: Issue) -> None:
        self.issue_after_run = issue

    def prepare(self, failed_session: str | None) -> _delivery_records.IssuePromptDelivery | None:
        """Drop the failed session durably before any fallible replacement read or new charge."""
        if not self._drop_session(failed_session):
            return None
        selected = self.request.fresh_delivery
        if selected is not None:
            return selected
        try:
            read = self._read_requirements()
        except (GithubException, OSError):
            log.exception("issue=#%d could not read replacement requirements", self.request.issue.number)
            return None
        return None if read is None else read.conversation()

    def needed(self, plan: _models._DevResumePlan, agent_result: AgentResult) -> bool:
        """Whether a poisoned session earns this issue a second spawn.

        Not while a poll has this issue latched closed: a replacement would be
        a second agent, on somebody's repository, against work nobody wants. A
        close observed here leaves the session pinned; one during the
        preparation finds its removal checkpointed.
        """
        return (
            plan.session.session_id is not None
            and not plan.fresh_spawn
            and _session._is_poisoned_session_failure(
                plan.session.backend, agent_result,
            )
            and not self.issue_closed()
        )

    def issue_closed(self) -> bool:
        """Whether a poll has this issue latched closed, asked without a request."""
        slug, issue_number = self.request.spec.slug, self.request.issue.number
        if not _observations.close_observed(slug, issue_number):
            return False
        log.warning(
            "repo=%s issue=#%d was observed closed by a poll before the poisoned session's replacement",
            slug, issue_number,
        )
        return True

    def _read_requirements(self) -> _prompt_context.IssueRequirements | None:
        request, issue = self.request, self.issue_after_run
        if issue is None:
            log.warning(
                "issue=#%d holding fresh retry because the pause check could not read the issue", request.issue.number,
            )
            return None
        return _prompt_context.IssueRequirements.read(issue, request.state)

    def _drop_session(self, failed_session: str | None) -> bool:
        state = self.request.state
        if state.get(_state._DEV_SESSION_ID) != failed_session:
            log.info("issue=#%d holding fresh retry because the session pin changed", self.request.issue.number)
            return False
        owed = self.request.owed
        if owed is not None and not _run_ledger.owed_start_stands(state, owed.at):
            log.info("issue=#%d holding fresh retry because the owed start changed", self.request.issue.number)
            return False
        guard = self._drop_guard()
        _retirement._clear_dev_session_pins(state)
        if owed is not None:
            state.set(_ledger.AGENT_RUN_OWED_REPLACEMENT, owed.at)
        outcome = _pinned_commit.commit(self.request.gh, self.request.issue, guard, state.state_data)
        if outcome.status is _commit_models.CommitStatus.COMMITTED:
            _pinned_commit.takes_in(state, outcome.reading.state_data, guard.owned)
            return True
        state.withheld = True
        log.warning("issue=#%d could not checkpoint the failed session (%s)", self.request.issue.number, outcome.status)
        return False

    def _drop_guard(self) -> _commit_models.PinnedCommit:
        """The guard the session drop commits under.

        It asks for the conversation, command, and retirement record the resume
        ran on, and for a launch owed its start and any frozen fields of its
        road as well.
        """
        owned = _SESSION_PINS
        prerequisites = {_state._DEV_SESSION_ID, _state._DEV_AGENT, _state._DEV_SESSION_RETIREMENT}
        if self.request.owed is not None:
            owned = owned | {_ledger.AGENT_RUN_OWED_REPLACEMENT}
            prerequisites.update(_ledger.OWED_START_FIELDS)
            if self.request.completion is not None:
                prerequisites.update(field for field, _ in self.request.completion.handoff.frozen)
        return _commit_models.PinnedCommit.capture(self.request.state, prerequisites=prerequisites, owned=owned)
