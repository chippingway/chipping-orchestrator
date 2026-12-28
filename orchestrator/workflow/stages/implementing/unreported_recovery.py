# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Committed work no recorded report describes, held before it is published.

Every recovery here republishes an EARLIER run's commits -- the restart shortcut
and each road answering a size-gate record -- with an `invoked=False` result
that records no report. So what describes the work is a debt still owed, or a
settled pair about THIS commit, branch and pull request, re-read where it
settled with the requirements before it vouches for anything; or the commit is
one a run that never COMPLETED left, owing none by design. Anything else is the
lost-write window the recording exists to close, held under
`report_undeliverable` before anything is measured, pushed or opened.

That waiver has one exception, held the same way: where a report an earlier
run recorded is still waiting to go out, the commit an unfinished run left on
top of it is one that report does not describe.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.agents.models import AgentResult
from orchestrator.config import models as _config_models
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.git.worktrees import naming as _naming
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    report_delivery as _report_delivery,
    report_delivery_state as _delivery_state,
    report_locations as _report_locations,
    report_outcome_models as _outcome_models,
    report_outcomes as _report_outcomes,
    report_record_state as _record_state,
)
from orchestrator.workflow.stages.implementing import (
    late_publication_state as _late_publication_state,
    models as _models,
    report_handoff as _report_handoff,
    session_read as _session_read,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

# The pinned reasons a failed run's floor is read under: the two parks that
# keep one, and no reason at all.
_FLOOR_PARK_REASONS = (_state._PARK_EXECUTION_FAILED, _state._AGENT_SILENT, None)

# Why a recovered publication is held: commits no recorded report describes,
# which is the window the recording exists to close.
_UNRECOVERED_PARK = (
    "{mentions} this issue's branch carries committed work an earlier tick's "
    "developer finished, and no completion report of that run is recorded -- "
    "a failed write, or a restart before it. Nothing was published, because "
    "handing this on would send a reviewer an implementation nobody described. "
    "Reply and the orchestrator resumes the session; the report it writes then "
    "is the one that gets published, and it needs no new commit to deliver it."
)

# Why an unfinished run's commit is held over a report an earlier run recorded.
_UNFINISHED_RUN_PARK = (
    "{mentions} this issue's developer session committed new work and did not "
    "finish, while the report an earlier run recorded is still waiting to go "
    "out. That report describes the branch as that run left it, not the "
    "commit now on top of it, so the new commit was not pushed: it is still "
    "in the worktree, and the report is still recorded on the pinned comment. "
    "Reply and the orchestrator resumes the session; the report it writes "
    "then describes the branch as it stands and is the one that gets "
    "published, and it needs no new commit to deliver it."
)


def _recovery_result(state: PinnedState, message: str) -> AgentResult:
    """The result a recovery hands the publication seam in place of a run's.

    `invoked=False`: nothing produced it, so it records no report. The session
    travels so a pull request it opens still names the developer.
    """
    return AgentResult(
        session_id=_session_read._read_dev_session(state).session_id,
        last_message=message,
        exit_code=0,
        timed_out=False,
        stdout="",
        stderr="",
        invoked=False,
    )


def _waives_an_incomplete_run(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    work: _models._AgentWork,
    *,
    stranded: bool = False,
) -> None:
    """Remember the commit a run that never completed left, owing no report.

    For a process that ran and did not finish, and for the commit a timeout
    stranded that the quiet recovery hands on under a sentence of its own. The
    commit is the head the size gate goes on to measure; an unread head waives
    nothing. Written before the gate, since a recovery after a process that
    died in it reads the waiver off the pinned comment, and one only held in
    memory would park that commit as a report somebody lost.

    A run that DID complete retires it instead, in memory: the report the
    seam records next describes the branch it leaves, commits an earlier
    unfinished run made included, so `_holds_an_unfinished_run` has nothing to
    hold -- and the write that records that report, or parks the run for the
    one it lacks, carries the retirement with it. Written apart, a process
    dying between the two would leave the new report beside a waiver it
    retired, and a recovery would hold the report as an older run's.
    """
    if not (stranded or work.agent_result.invoked):
        return
    outcome = _report_outcomes._report_outcome_of_run(work.agent_result)
    if not (stranded or outcome in _report_outcomes.INCOMPLETE_RUNS):
        if state.get(_state._INCOMPLETE_RUN_SHA):
            state.set(_state._INCOMPLETE_RUN_SHA, None)
        return
    head = _verification_probes._head_sha(work.worktree) or None
    if state.get(_state._INCOMPLETE_RUN_SHA) != head:
        state.set(_state._INCOMPLETE_RUN_SHA, head)
        gh.write_pinned_state(issue, state)


def _holds_an_unfinished_run(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    work: _models._AgentWork,
) -> bool:
    """Hold the commit an unfinished run left over an earlier run's report.

    True where it held. A report still waiting to go out -- a delivery, or the
    transaction it became -- describes the branch as the run that WROTE it left
    it, and the waiver names a commit a later run added and never reported:
    most sharply a session a report park resumed that committed and timed out.
    Pushed, the delivery would be bound to a commit it never described, or the
    transaction stranded on a pull request no longer standing on its commit --
    either one retried on every tick with no developer run and no park.

    So it parks before anything is measured or pushed, the record kept: a
    reply resumes the session, and the completed run that answers it retires
    the waiver with a report of the branch as it stands.
    """
    waived = state.get(_state._INCOMPLETE_RUN_SHA)
    if not waived or not (
        _delivery_state.carries_delivered_report(state)
        or _record_state.carries_pending_report(state)
    ):
        return False
    proved = isinstance(work, _models._RecoveredWork) and work.candidate_sha
    if (proved or _verification_probes._head_sha(work.worktree)) != waived:
        return False
    log.error(
        "issue=#%d carries %s, which a run that did not finish left over a "
        "report an earlier run recorded; publishing nothing and holding for "
        "a human", issue.number, waived,
    )
    _report_delivery.parks_an_undeliverable_report(
        gh, issue, state, _UNFINISHED_RUN_PARK.format(
            mentions=config.HITL_MENTIONS,
        ),
    )
    return True


def _holds_unreported_work(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    source_sha: str,
) -> bool:
    """Hold recovered work no standing report describes; True where it held.

    `source_sha` is the commit the recovery republishes: the head the restart
    shortcut found, or the candidate a gate record named.
    """
    if _report_delivery.owes_a_report(state):
        return False
    # Compared, never parsed: the commit a recovery proved is the one thing a
    # value here can match, so a hand edit or a truncation waives nothing.
    if source_sha and state.get(_state._INCOMPLETE_RUN_SHA) == source_sha:
        return False
    settled = _report_locations.settled_publication(
        state, spec.slug,
        _late_publication_state._published_pull_request(state),
        _naming._resolve_branch_name(state, spec, issue.number),
        source_sha,
    )
    if settled is not None:
        return _report_handoff._holds_a_moved_settlement(gh, issue, state, settled)
    _report_delivery.parks_an_undeliverable_report(
        gh, issue, state, _UNRECOVERED_PARK.format(
            mentions=config.HITL_MENTIONS,
        ),
    )
    return True


def _attributable_failed_run_commit(
    state: PinnedState,
    prepared: _models._PreparedDevRun,
    head: str,
    inherited_floor: str,
) -> bool:
    """True when an intentional retry returned a report over a commit from a failed run.

    When a run commits work and then parks without publishing it, the commit
    is attributable to that run rather than an inherited floor. Its park is
    `agent_execution_failed`, taken past unfinished tool steps, or
    `agent_silent` where an account quota stopped it -- beside such steps or
    over a commit it left with the tree unclean -- and either keeps the run's
    floor (`pre_implement_sha`). Its intentional `/orchestrator continue` retry may
    return a valid `REPORT: READY` with no HEAD change
    (`head == prepared.before_sha`). In that recovery sequence, the clean
    ahead-of-base commit attributable to the failed run is published through
    the normal report, size, push, and PR gates.
    """
    if state.get(_pinned_keys.PARK_REASON) not in _FLOOR_PARK_REASONS:
        return False
    pre_sha = state.get(_state._PRE_IMPLEMENT_SHA)
    if not isinstance(pre_sha, str) or not pre_sha or head == pre_sha:
        return False
    if head == inherited_floor or prepared.agent_result.unfinished_steps:
        return False
    outcome = _report_outcomes._report_outcome_of_run(prepared.agent_result)
    return isinstance(outcome, _outcome_models._ReadyReport)
