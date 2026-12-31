# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The parks that can clear without anyone commenting.

A push that lost a race and an agent killed by its own timeout are both
conditions the next tick can simply re-attempt, but neither produces the human
reply the awaiting-human resume waits for. Without a silent retry the issue
stays parked on a failure that already went away.

The recovery spawns no agent and posts nothing of its own, the follow-up it words included. For the two parks that
touch git, a missing worktree, a push that fails again, and -- for a timed-out fix -- a status listing loose paths or
a `pre_dev_fix_sha` that is no string each answer `stuck`, since a park left standing costs a poll and publishing
blind costs the PR. Neither of the last two proves the rest: a status nobody could read lists no paths, and a starting
head nobody could read is recorded as "". What a timed-out fix clears or publishes on is the branch's own proof behind
them (`stranded._stranded_evidence`).

What answers each park and what leaves it standing is in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`, and the
"Recovery follow-up" a healed one earns in
`docs/state-machine.md#_handle_in_review-label-in_review`.
"""
from __future__ import annotations

from pathlib import Path
from types import MappingProxyType

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_push as _late_push,
    late_records as _late_records,
)
from orchestrator.workflow.stages.validating import (
    drift_reports as _drift_reports,
    rounds as _rounds,
    state as _state,
    stranded as _stranded,
)

# An HTML comment, so it is invisible in the rendered issue thread.
_RECOVERY_FOLLOWUP_MARKER = "<!--orchestrator-recovery-followup-->"

# The clause each (park reason, recovery outcome) pair earns in the follow-up.
# Keyed by both because the same word means different work depending on what
# parked: a `pushed` that finishes a `push_failed` is the retry the operator
# was pinged about, while a `pushed` that finishes an `agent_timeout` is a
# commit nothing had published yet reaching the pull request.
_RECOVERY_DETAILS = MappingProxyType({
    (_state._REASON_PUSH_FAILED, _state._OUTCOME_PUSHED):
        "the failed push was retried and succeeded",
    (_state._REASON_AGENT_TIMEOUT, _state._OUTCOME_PUSHED):
        "a commit the branch was carrying unpublished was pushed",
    (_state._REASON_AGENT_TIMEOUT, _state._OUTCOME_CLEARED):
        "the branch was carrying nothing the pull request had not got",
    (_state._REASON_REVIEWER_TIMEOUT, _state._OUTCOME_CLEARED):
        "the reviewer is being re-spawned",
    (_state._REASON_REVIEWER_FAILED, _state._OUTCOME_CLEARED):
        "the reviewer is being re-spawned",
})


def _recover_failed_push(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    worktree: Path,
) -> str:
    """Retry a push an earlier tick could not land, through the gate.

    The ordinary answer here is the approval bypass: the gate recognizes the
    commit it approved and has still to push and hands it straight back. What
    the call buys is the case that bypass does not cover -- a developer who
    committed again since, or a pull request that moved or closed under the
    park -- and the push named and pinned by what came back.
    """
    # No commit is named, because this recovery read none: the park says a
    # push failed, and which commit it was for lives on the approval the gate
    # recognizes for itself.
    return _publish_recovered_fix(
        _late_records._gate(gh, spec, issue, state, worktree),
    )


def _recover_timed_out_fix(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    worktree: Path,
) -> str:
    """Answer a timed-out fix from the branch it left; stuck over listed loose paths or no string `pre_dev_fix_sha`."""
    if _worktree_status._worktree_dirty_files(worktree):
        return _state._OUTCOME_STUCK
    before_sha = state.get(_state._PRE_DEV_FIX_SHA)
    if not isinstance(before_sha, str):
        return _state._OUTCOME_STUCK
    current_sha = _verification_probes._head_sha(worktree)
    return _answers_the_branch_the_run_left(
        _late_records._gate(gh, spec, issue, state, worktree),
        committed=bool(current_sha) and current_sha != before_sha,
    )


def _answers_the_branch_the_run_left(
    gate: _late_gate_models._Gate, *, committed: bool,
) -> str:
    """Answer a timed-out round from the BRANCH, not from the run; a refused reading answers `unsettled`.

    `committed` decides one thing, and only for a stranded commit on the requirements-drift road. Where it takes the
    commit for the killed run's, the debt is staged here and the push behind refuses on it (`late_push._publishes`);
    where it does not, the answer is `unsettled` too. Why, and what `pre_dev_fix_sha` says of the run, is in
    `docs/state-machine.md#_handle_validating-label-workflowvalidating`.
    """
    state = gate.state
    evidence = _stranded._stranded_evidence(
        gate.spec, gate.worktree, state, gate.issue,
    )
    if evidence.settled:
        state.set(_state._PRE_DEV_FIX_SHA, None)
        return _state._OUTCOME_CLEARED
    if not evidence.stranded:
        return _state._OUTCOME_UNSETTLED
    if state.get(_state._OPEN_DRIFT):
        if not committed:
            return _state._OUTCOME_UNSETTLED
        _drift_reports._owes_the_undescribed(state)
    published = _publish_recovered_fix(
        gate, evidence.candidate, evidence.stranded,
    )
    if published == _state._OUTCOME_PUSHED:
        state.set(_state._PRE_DEV_FIX_SHA, None)
    return published


def _publish_recovered_fix(
    gate: _late_gate_models._Gate, candidate: str = "", entered_head: str = "",
) -> str:
    """Measure a commit a park left unpublished, then push what it earned.

    No developer ran on this tick, so the reading is
    taken as a reconciliation -- a head that is not the commit the record
    names is a checkout something moved, not a run's output.

    `entered_head` is the head this push replaces and `candidate` the commit the CALLER read and is publishing as,
    each where it read one. The failed-push recovery names none: where the gate approved its commit, the approval
    records the head that push is pinned to.

    A round this push spends, if any (`rounds._spends_for_an_owed_publication`), rides its own write alone, which is
    what makes a recovery that runs twice count once. This tick has no run
    behind it, so the value it would compute is read off the counter itself --
    and a retry over a publication that is already settled would read a
    counter the tick which settled it has already moved. The gate is silent on
    exactly that reading, so leaving the count to it is what ties the round to
    the push that earned it rather than to the poll that noticed.
    """
    branch = _naming._resolve_branch_name(
        gate.state, gate.spec, gate.issue.number,
    )
    owed = _rounds._spends_for_an_owed_publication(gate.state)
    published = _late_push._publishes(
        gate, branch,
        _late_gate_models._Entered(
            reconciling=True,
            spends=owed,
            candidate=candidate,
            head=entered_head,
        ),
    )
    if published.held:
        # The park the gate took mutates state in memory, and no caller of a
        # held recovery writes it: they clear nothing and announce nothing,
        # which is right, and would leave a posted notice with the OLD reason
        # and watermark still durable -- so the same retry fires next tick and
        # the human is asked again. A hold over work no report describes
        # parks nothing, and this write is what records the debt the drift
        # road staged for it.
        gate.gh.write_pinned_state(gate.issue, gate.state)
        return _state._OUTCOME_HELD
    if not published.landed:
        return _state._OUTCOME_STUCK
    return _state._OUTCOME_PUSHED


def _try_recover_validating_transient_park(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
) -> str:
    """Quietly attempt to clear a transient validating park.

    Returns one of:
      * ``"stuck"`` -- the underlying condition has not resolved.
      * ``"unsettled"`` -- the BRANCH withheld the clear, by a refused reading
        or by a commit the drift road may not publish, so the park stands and
        nothing may reinterpret it.
      * ``"held"`` -- the publication seam held the candidate this retry was
        about, and the pinned state that hold left is already sent
        (`_publish_recovered_fix`).
      * ``"cleared"`` -- the park can be cleared with nothing to push: a
        reviewer-side one, whose branch is not read, or a timed-out fix whose
        branch is in sync.
      * ``"pushed"`` -- the push this retry made landed.

    The two parks that touch git have the record's branch and the tree at the
    issue's path admitted first (`creation._retained_checkout`), since a
    timed-out fix the pull request already carries clears without reaching the
    push seam's own proof. A refusal (`naming.BranchRefused`) leaves the park,
    the record, and the thread as they stand; a checkout not found is stuck.
    """
    park_reason = state.get(_pinned_keys.PARK_REASON)
    if park_reason in (_state._REASON_REVIEWER_TIMEOUT, _state._REASON_REVIEWER_FAILED):
        return _state._OUTCOME_CLEARED
    if park_reason not in (_state._REASON_PUSH_FAILED, _state._REASON_AGENT_TIMEOUT):
        return _state._OUTCOME_STUCK
    _naming._resolve_branch_name(state, spec, issue.number)
    worktree = _worktree_creation._retained_checkout(spec, issue.number, rebasing=True)
    if worktree is None:
        return _state._OUTCOME_STUCK
    if park_reason == _state._REASON_PUSH_FAILED:
        return _recover_failed_push(gh, spec, issue, state, worktree)
    return _recover_timed_out_fix(gh, spec, issue, state, worktree)


def _episode_already_announced(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Whether a comment `comments_after` returns past the watermark carries the follow-up marker, whoever wrote it."""
    watermark = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    return any(
        _RECOVERY_FOLLOWUP_MARKER in (issue_comment.body or "")
        for issue_comment in gh.comments_after(issue, watermark)
    )


def _recovery_followup_comment(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    park_reason: object,
    outcome: str,
) -> str | None:
    """The follow-up a park that just healed itself owes the issue, or None.

    Returns None with no `last_action_comment_id`, since nothing then says a mention was
    posted, None for a reason/outcome pair `_RECOVERY_DETAILS` does not name,
    so a park reason added to `_VALIDATING_TRANSIENT_PARK_REASONS` later
    stays silent until someone writes the sentence that describes it, and None
    again when `_episode_already_announced` finds the marker past that
    watermark. The thread read runs last, so only a tick that has both a
    mention to retire and words for what healed pays for it.
    """
    if state.get(_pinned_keys.LAST_ACTION_COMMENT_ID) is None:
        return None
    detail = _RECOVERY_DETAILS.get((park_reason, outcome))
    if detail is None:
        return None
    if _episode_already_announced(gh, issue, state):
        return None
    return (
        f":arrows_counterclockwise: Recovered automatically: {detail}; "
        f"processing resumed. No action needed.\n\n{_RECOVERY_FOLLOWUP_MARKER}"
    )
