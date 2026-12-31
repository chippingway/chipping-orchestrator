# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The account-quota stop that retires a developer conversation, decided as each attempt returns.

A backend can keep handing the same stale quota terminal back on a conversation
that hit one, whatever a later turn did, so the next permitted developer run
has to be a fresh conversation. The verdict is the normalized one on the run's
failure record (`AgentResult.terminal_failure.quota_exhausted`), which only
Antigravity fills.

What a stop retires, and how a retirement nothing confirmed holds the tick and
every later launch, is in
`docs/state-machine.md#_handle_implementing-label-workflowimplementing`.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.agents.models import AgentResult, is_shutdown_sweep_interrupted
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import pinned_commit_models as _commit_models
from orchestrator.workflow.stages.implementing import (
    quota_record as _quota_record,
    session_retirement as _session_retirement,
)

log = logging.getLogger("orchestrator.workflow")

# Why the record says the conversation was retired: the event reason the quota
# park reports itself by.
_QUOTA_REASON = "agent_session_limit"


def _quota_failure(agent_result: AgentResult) -> bool:
    """True iff the run's failure record names an exhausted account quota, whatever else it left."""
    failure = agent_result.terminal_failure
    return failure is not None and failure.quota_exhausted


def _armed(gh: GitHubClient, issue: Issue, launched: str | None) -> bool:
    """Owe, on the host, the retirement of the conversation an Antigravity launch runs; whether it may be made.

    `launched` is the conversation it resumes, None for a fresh spawn. A host
    that will not take the record holds the launch, whose stop would
    otherwise be kept by this process alone.
    """
    if _quota_record._OwedRetirement.armed(gh, issue, launched):
        return True
    log.warning(
        "issue=#%d this host keeps no record of the retirement an AGY launch of dev session %r "
        "could owe; holding the launch",
        issue.number, launched,
    )
    return False


def _retire_quota_conversation(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    agent_result: AgentResult,
    launched: str | None,
) -> bool:
    """Retire the conversation a quota-stopped attempt ran as, durably; whether the tick may go on.

    `launched` is the conversation the attempt was launched to resume, None
    for a fresh spawn, and stands in for an id the failed run omitted. A fresh
    spawn that named none retires what is pinned then in its place
    (`session_retirement._commit_dev_session_retirement`). An attempt no quota stopped -- a
    shutdown-sweep kill included -- settles what its launch armed, and goes on whether or
    not the record takes that.

    False holds the tick, for a retirement the commit could not confirm or one
    the host would not settle once it landed.
    """
    if not _quota_failure(agent_result) or is_shutdown_sweep_interrupted(agent_result):
        _quota_record._OwedRetirement.cleared(gh, issue)
        return True
    session_id = agent_result.session_id or launched
    log.info(
        "issue=#%d dev session %r stopped on an exhausted account quota; retiring it so the "
        "next developer run starts a fresh conversation",
        issue.number, session_id,
    )
    return _landed(gh, issue, state, _quota_record._OwedRetirement.owed(gh, issue, session_id))


def _reconcile(gh: GitHubClient, issue: Issue, state: PinnedState) -> None:
    """Land the retirement an earlier attempt left owed, where one is, ahead of a resume's plan.

    A retirement that lands now is one the plan already reads. One refused or
    never confirmed withholds the state (`_landed`), and so does a record
    that names no retirement -- one that will not read, or an arming nothing
    resolved: the plan is then made over a pin that record may stand for.
    """
    owed = _quota_record._OwedRetirement.recorded(gh, issue)
    if owed is not None and owed.legible:
        _landed(gh, issue, state, owed)
    elif owed is not None:
        state.withheld = True


def _holds_the_launch(gh: GitHubClient, issue: Issue, state: PinnedState) -> bool:
    """Whether a developer launch has to wait for a retirement an earlier attempt left owed.

    It waits while one is owed that will not land or stays owed on the host
    once it lands, while the record names no retirement anyone can land --
    it will not read, or the launch it was armed for never resolved it --
    and on any tick whose state is withheld,
    which could write nothing the launch leads to -- even once the retirement
    lands on it.
    """
    owed = _quota_record._OwedRetirement.recorded(gh, issue)
    if owed is not None and not owed.legible:
        log.error(
            "issue=#%d its quota retirement record at %s names no retirement this poller can land -- it "
            "will not read, or the AGY launch it was armed for never resolved it; holding every developer "
            "launch until an operator writes the retirement it owes or settles it",
            issue.number, owed.path,
        )
        return True
    if owed is not None and not _landed(gh, issue, state, owed):
        return True
    return state.withheld


def _landed(gh: GitHubClient, issue: Issue, state: PinnedState, owed: _quota_record._OwedRetirement) -> bool:
    """Commit the `owed` retirement over `state`; whether it landed, and the host settled it where this asked it to.

    One refused or never confirmed withholds `state` from the whole-state
    writer for the rest of the tick, which could write over what another writer
    landed. One that lands over a state already withheld keeps its record all
    the same, so the next developer launch on a tick that can write lands it
    again -- a commit that sends nothing, the comment already reading as its
    candidate -- and drops it. One the host will not drop once it lands is still
    owed.
    """
    outcome = _session_retirement._commit_dev_session_retirement(
        gh, issue, state, owed.session_id, _QUOTA_REASON,
    )
    if outcome.status is not _commit_models.CommitStatus.COMMITTED:
        state.withheld = True
        log.warning(
            "issue=#%d could not land the retirement of dev session %r (%s); holding every "
            "developer launch and writing nothing over the comment until it lands",
            issue.number, owed.session_id, (outcome.refusal or outcome.status).value,
        )
        return False
    if state.withheld or owed.settle():
        return True
    log.warning(
        "issue=#%d landed the retirement of dev session %r, but this host still records it owed at %s; "
        "holding every developer launch until it can be cleared",
        issue.number, owed.session_id, owed.path,
    )
    return False
