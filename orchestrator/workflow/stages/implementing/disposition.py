# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Attribute an implementation run's output and settle its timeout or result.

Both ends of a run must be readable before a changed head counts as its
work. The inherited floor remains separate from the run's starting head.
Where the run's own capture stands pending, the head it left is
the one that capture names, and a count of the branch that did not return is
no proof the run left nothing: the capture is kept and the tick held with
nothing written (`captured_report.parks_beside_the_capture`), for the
recovery to read again with no developer run.

What each outcome earns is in `docs/state-machine.md#_handle_implementing-label-workflowimplementing`.
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import (
    creation as _worktree_creation,
    naming as _naming,
)
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.dev_session import parks as _parks, session_read as _session_read, state as _dev_state
from orchestrator.workflow.dev_session.captured_report import parks_beside_the_capture, pending_source
from orchestrator.workflow.engine import (
    guards as _guards,
    report_redelivery as _report_redelivery,
)
from orchestrator.workflow.stages.implementing import (
    candidate_recovery as _candidate_recovery,
    late_approval_reading as _late_approval_reading,
    late_park_state as _late_park_state,
    models as _models,
    state as _state,
    unreported_recovery as _unreported_recovery,
)


def _park_agent_timeout(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    parked: _guards._ParkedRun,
) -> None:
    """Park an implementer timeout whose commit, if it left one, this tick does not publish.

    Tags the park `agent_timeout` and stages the pre-agent SHA for the quiet
    recovery. A run an account quota stopped parks as that session limit
    instead, through the shared question park (`parks._park_session_limit`).

    The park is bounded, as `guards._park_awaiting_human` has it after a run: a
    tick that reaches the quiet recovery skips it only for a reply still deliverable or
    reserved, so a stamp past the one meant to end the park would have it run instead.
    """
    if _session_read._is_session_limit(parked.agent_result):
        _parks._on_question(gh, issue, state, parked)
        return
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} agent timed out after "
        f"{config.AGENT_TIMEOUT}s, manual intervention needed.",
        reason=_state._AGENT_TIMEOUT,
        keep_reason=True,
        bounded=True,
    )
    state.set(_dev_state._PRE_IMPLEMENT_SHA, parked.before_sha or "")


def _try_recover_implementing_timeout_park(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState
) -> str:
    """Quietly publish a clean commit found under an implementer timeout's park.

    Returns:
      * ``"pushed"`` -- the recovery ACTED: the park was cleared and the commit handed to
        `_publish_committed_work`, whether that published it, held it, or parked it again.
      * ``"stuck"`` -- nothing safely recoverable; nothing was changed.

    The branch and the checkout are admitted before anything is read off the
    tree, for the reason `candidate_recovery._holds_unreconciled_candidate`
    gives, and a refusal raises `naming.BranchRefused` with the park standing.
    """
    _naming._resolve_branch_name(state, spec, issue.number)
    wt = _worktree_creation._retained_checkout(spec, issue.number, rebasing=True)
    if wt is None or not _candidate_recovery._carries_a_late_commit(spec, state, wt):
        return _state._REASON_STUCK
    state.clear_park()
    state.set(_dev_state._PRE_IMPLEMENT_SHA, None)
    work = _models._AgentWork(_unreported_recovery._recovery_result(
        state,
        "(orchestrator recovery: publishing commit produced around the agent "
        "timeout)",
    ), wt)
    _unreported_recovery._waives_an_incomplete_run(
        gh, issue, state, work, stranded=True,
    )
    _candidate_recovery._publish_committed_work(gh, spec, issue, state, work)
    return "pushed"


def _run_left_commits(
    spec: _config_models.RepoSpec, state: PinnedState, prepared: _models._PreparedDevRun,
) -> bool | None:
    """True when there is committed work for THIS disposition to publish; None where the branch would not count.

    Ordinarily the head has to differ from both the tip the branch inherited
    (`_inherited_floor`) and the one this run started from, for the reason
    `docs/workflow.md#the-size-gate-and-the-late-adjudication` gives. A recovered
    run answers on the count alone, since its commits predate the tick.

    A head that fails that test has two exceptions, each its owner's: a report over a commit taken as an earlier
    failed run's (`_attributable_failed_run_commit`), and a report redelivered for a debt still owed, which compares
    the head with neither.

    A run that left a tool step running did not finish, so nothing it left
    is this disposition's to publish.
    """
    if prepared.agent_result.unfinished_steps:
        return False
    left = _worktree_creation._has_new_commits(spec, prepared.worktree, unread=None)
    if not left or prepared.recovered:
        return left
    head = pending_source(state, prepared.agent_result) or _verification_probes._head_sha(prepared.worktree)
    if not _attributable_run(prepared, head):
        return False
    if (head != _inherited_floor(state) and head != prepared.before_sha) or (
        _unreported_recovery._attributable_failed_run_commit(
            state, prepared, head, _inherited_floor(state),
        )
    ):
        return True
    return _report_redelivery.redelivers_an_owed_report(
        spec, state, prepared.agent_result, prepared.worktree, unread=None,
    )


def _attributable_run(
    prepared: _models._PreparedDevRun, after_sha: str,
) -> bool:
    """Whether the head the run left can be told from the one it started on: both ends of it read."""
    return bool(prepared.before_sha) and bool(after_sha)


def _inherited_floor(state: PinnedState) -> str:
    """The tip this branch already carried before the run being disposed.

    The read-only baseline first, because it is the narrower claim -- a
    handoff certified that exact tip -- then the candidate the size gate froze,
    then the commit an approval still owes a publication for.
    """
    baseline = state.get(_state._READ_ONLY_BASELINE_SHA)
    if baseline:
        return str(baseline)
    return (
        _late_park_state._recorded_candidate(state)
        or _late_approval_reading._approved_commit(state)
    )


def _timeout_left_commits(
    spec: _config_models.RepoSpec,
    prepared: _models._PreparedDevRun,
    after_sha: str,
) -> bool:
    """True when the head moved during a killed run and the branch is ahead of base, with no tool step unfinished.

    Why both readings are taken is in the section the module docstring names.
    """
    if prepared.agent_result.unfinished_steps:
        return False
    if not _attributable_run(prepared, after_sha):
        return False
    if after_sha == prepared.before_sha:
        return False
    return _worktree_creation._has_new_commits(spec, prepared.worktree)


def _dispose_agent_result(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    prepared: _models._PreparedDevRun,
) -> None:
    """Dispose an implementing run that returned, timed out or not: published, parked, or held.

    A quota stop's commit, timed out or not, publishes only over a tree provably clean:
    over any other the publication seam would park the tree, under a reason
    that can refuse the bare continue the quota needs, so it parks as the
    session limit instead with the work left in the checkout.

    A RECOVERED run publishes only where a debt still owed, a settled report, or
    a waiver accounts for its commits (`unreported_recovery`).
    """
    parked = _guards._ParkedRun(
        prepared.agent_result,
        _guards._ROUTE_DEV_RUN,
        before_sha=prepared.before_sha,
    )
    held = (
        _session_read._is_session_limit(prepared.agent_result)
        and not _worktree_status._worktree_status(prepared.worktree).is_clean
    )
    if prepared.agent_result.timed_out:
        after_sha = _verification_probes._head_sha(prepared.worktree)
        if not held and _timeout_left_commits(spec, prepared, after_sha):
            _candidate_recovery._publish_committed_work(
                gh,
                spec,
                issue,
                state,
                _models._AgentWork(prepared.agent_result, prepared.worktree),
            )
        else:
            _park_agent_timeout(gh, issue, state, parked)
        gh.write_pinned_state(issue, state)
        return

    left = not held and _run_left_commits(spec, state, prepared)
    if not left:
        # None is a branch that would not count; False publishes nothing of this run's.
        if parks_beside_the_capture(gh, issue, state, prepared.agent_result, unread=left is None):
            _parks._on_question(gh, issue, state, parked)
        gh.write_pinned_state(issue, state)
        return
    if prepared.recovered and _unreported_recovery._holds_unreported_work(
        gh, spec, issue, state, prepared.before_sha,
    ):
        return
    _candidate_recovery._publish_committed_work(
        gh,
        spec,
        issue,
        state,
        _models._AgentWork(prepared.agent_result, prepared.worktree),
    )
    gh.write_pinned_state(issue, state)
