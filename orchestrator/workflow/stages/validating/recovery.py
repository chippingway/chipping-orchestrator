# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The parks that can clear without anyone commenting.

A push that lost a race and an agent killed by its own timeout are both
conditions the next tick can simply re-attempt, but neither produces the human
reply the awaiting-human resume waits for. Without a silent retry the issue
sits parked forever on a failure that already went away.

So the recovery runs quietly and answers in one of three words. It must not
spawn an agent or post anything -- the caller owns the visible side, so a tick
that is still stuck produces no churn at all. It IS allowed to move the review
round, and it is the only writer permitted to while the park flags are still
set: a timeout that had already committed gets its push finished here, and
that landed commit is a head the reviewer has not seen.

A commit an `agent_timeout` left is also work no report describes, where the
park it is clearing came off the requirements-drift road: the run that made it
was killed before it could report. Nothing here can ask a session that is
gone, so the debt for it is staged, and the push onto the pull request holds
on that very debt (`late_push._publishes`): nothing is measured, pushed, or
counted, this recovery's own write behind the hold records the debt, and the
park stands for
the human the timeout already asked -- whose reply resumes the session that
can write the report the commit goes out with.

A timeout that committed NOTHING is the same question asked of the branch
rather than of the run: an earlier resume can have committed and been
interrupted before anything was written, so the retry finds the head exactly
where it left it while the branch still carries work the pull request has not
got. So the branch is PLACED before anything clears, on every road rather than
on the drift one alone -- a reading that refused is no evidence the branch is
where the pull request is, and cleared on one the reviewer runs over a
checkout nothing accounted for. A commit found that way is published through
the gate like any other, except on the drift road, where it is also work no
report describes: there the park stands and the human the timeout already
asked is who answers it. That hold and every refusal beside it answer
`unsettled` rather than `stuck`, which is what keeps the branch reading out of
the worktree-drift reroute a stuck retry earns: the reading IS what is in
question, and a relabel taken over one clears the park and hands the checkout
to a road that stages no debt for the head it publishes.

`push_failed` and `agent_timeout` are the two that actually touch git;
the reviewer timeout and crash clear on sight, because there is no dev work
to finish, only a reviewer to re-spawn. The other reviewer-side parks -- an
approval without valid evidence, a verdict nothing could record -- never reach
here: neither is a condition that goes away on its own, so each waits for the
reply that buys that reviewer. Every probe fails closed -- a missing
worktree, a dirty tree, an unreadable `pre_dev_fix_sha`, a push that fails
again -- since leaving the park standing costs a poll and publishing blind
costs the PR. WHICH word it fails closed with says what else may act on the
park: `"stuck"` is a condition the drift reroute behind this one may still
reinterpret as a base advance, and `"unsettled"` is the branch reading
refusing, which nothing may.

`_recovery_followup_comment` is the one sentence a healed park owes the thread,
and it is decided here because the pair it is keyed by -- the reason parked and
the word the probe answered with -- is this module's own vocabulary. Choosing
the text is all that happens: the caller that clears the flags is what posts
it, so the probe stays as quiet as its contract says and a tick that is still
stuck still says nothing at all. The mention that filed the park is what earns
the reply, so a park with no `last_action_comment_id` behind it answers None --
nothing was said, so nothing needs taking back -- and so does a reason/outcome
pair the table does not name, rather than guess at wording for it.

"At most once per episode" is answered from the thread rather than from pinned
state, because the post and the write that clears the park cannot be made one
operation: a process that dies between them leaves GitHub holding a comment
that no local record knows about, and any receipt written beside the clear
dies with it. So the follow-up carries `_RECOVERY_FOLLOWUP_MARKER` and the next
attempt looks for it among the comments past `last_action_comment_id` -- the
park's own mention id, which is what scopes the search to THIS episode, since a
later park stamps a higher watermark and cannot be silenced by an older
follow-up sitting below it. A forged marker costs its author the notification
they would have been spared anyway, which is why the cheap check is the right
one here.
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
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_push as _late_push,
    late_records as _late_records,
)
from orchestrator.workflow.stages.validating import (
    drift_reports as _drift_reports,
    report_settlement as _report_settlement,
    rounds as _rounds,
    state as _state,
    stranded as _stranded,
)

# Stamped on every follow-up so a later tick can recognize one it posted even
# when the pinned write that was supposed to record it never landed. An HTML
# comment, so it is invisible in the rendered issue thread.
_RECOVERY_FOLLOWUP_MARKER = "<!--orchestrator-recovery-followup-->"

_LAST_ACTION_COMMENT_ID = "last_action_comment_id"

# The clause each (park reason, recovery outcome) pair earns in the follow-up.
# Keyed by both because the same word means different work depending on what
# parked: a `pushed` that finishes a `push_failed` is the retry the operator
# was pinged about, while a `pushed` that finishes an `agent_timeout` is a
# commit nothing had published yet reaching the pull request.
#
# Both timeout clauses are about the BRANCH rather than about the run, because
# one word covers two histories on each: the killed run may have committed
# before it died, or it may have committed nothing and been standing on a
# commit an earlier interrupted resume left. What healed is the same event
# either way -- a commit reaching the publication, or the branch proving it
# carries none the publication has not got -- and the branch is the only
# witness left to which run made it, so a sentence crediting the timed-out run
# would be a guess on half of them.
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
    """Retry a push the previous tick could not land, through the gate.

    The commit is one an earlier tick already measured, so the ordinary answer
    here is the approval bypass: the gate recognizes the commit it approved
    and has still to push and hands it straight back. What the call buys is
    the case that bypass does not cover -- a developer who committed again
    since, or a pull request that moved or closed under the park -- and the
    push named and pinned by what came back.

    The debt is spent on the push that pays it. Without that the approval
    outlives the publication it was recorded for and freezes this branch out
    of the pre-tick base refresh for the rest of the issue's life, with the
    recovery that would have dropped it already finished.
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
    """Publish a commit the timeout killed the disposition before it saw.

    The one road to a published pull request that never reached the gate: the
    park was taken because the run timed out, so nothing measured the commit
    it turned out to have made. Pushing it from here would grow the pull
    request by an unadjudicated diff -- the exact publication the gate exists
    to stop -- so the reading happens before the push, with no developer
    having run on this tick.

    `pre_dev_fix_sha` is read for ONE thing here: whether the killed run
    committed at all. It is the head that run began at, which is where the
    round found the checkout rather than where the pull request is -- an
    earlier interrupted resume can have left a commit under it -- so it says
    nothing about the publication, and the branch is what says that.
    """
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
    """Answer a timed-out round from the BRANCH, not from the run.

    What the run did is a fact about the run, and the checkout is what the next
    reviewer reads. The two come apart in both directions. A run that left the
    head where it found it can be standing on a commit an EARLIER resume left
    -- interrupted before anything was written, so nothing on the pinned
    comment knows it exists -- and a run that DID commit can be standing on
    its own commit above that same one, with the pull request two commits
    below. Answered from the run alone, the first clears a park over work the
    pull request has not got, and the second names the head the round opened
    at as the publication it is replacing -- a commit the pull request may
    never have carried, which the gate refuses on and parks a human over.

    So the branch is placed instead, and the finding decides:

      * PROVED carrying nothing unpublished -- the ordinary answer -- clears
        the park, which is what the retry was for.
      * PROVED carrying a commit the pull request has not got is work to
        publish, and it goes out through the shared publication seam's size
        gate (`late_push._publishes`), named by the commit the reading
        froze and leased to the remote tip it counted that commit against.
        Both ends come off the reading for the same reason: they are the two
        halves of one push, and each read anywhere else is a claim about a
        world this tick did not see.
      * Anything else is a reading nobody took -- a tree nobody could read, a
        tree holding loose work, a fetch that failed, a divergence git would
        not count, a remote that moved, a checkout something moved mid-reading
        -- and holds. The cost of being wrong here is one more poll against a
        human the timeout has already asked; the cost the other way is a
        reviewer sent to a head nothing on the pull request carries.

    `committed` decides one thing, and only on the requirements-drift road,
    where an unpublished commit is also work no report describes and goes out
    only with a report that does. Where the killed run MADE it, the debt is
    staged here -- nothing here can ask a session that is gone -- and the
    push behind refuses on it (`late_push._publishes`), so the retry answers
    `held` with the debt written and the park standing for the reply the
    timeout already asked for: that reply resumes the developer, and the
    report the run writes is what publishes the commit. Where the run
    committed nothing, the commit belongs to a resume that already ended:
    the edit's obligation would go with the park, so the park stands and the
    reply it already asked for is what resumes the road that reports and
    publishes.

    The reading's holds answer `unsettled`, and that is the whole difference
    between them and a transient condition that merely has not cleared: what
    stands here is the branch reading, so the drift reroute a `stuck` retry
    falls through to may not reinterpret it as a base advance, clear the park,
    and publish the checkout through a road that stages no report debt for
    it. The killed run's `held` is kept out of that reroute too, as every
    hold the push answers is.

    The gate subject is built by the caller and handed over whole, because the
    reading below and the publication behind it have to be taken in the same
    checkout of the same issue: two of them spelled a step apart is how one
    ends up placing one worktree and pushing out of another.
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

    The tail both recoveries share, because the question they ask is the same
    one: a commit is sitting on this branch that the pull request does not
    carry, and what decides whether it may join it is what the pull request
    would come to with it. No developer ran on either tick, so the reading is
    taken as a reconciliation -- a head that is not the commit the record
    names is a checkout something moved, not a run's output.

    `entered_head` is the head the publication is standing on, which is what
    this push replaces, where the caller can name one. The timed-out recovery
    can, and it is the remote tip its own branch reading counted against --
    read rather than inferred, because the head the round OPENED at is where
    that round found the checkout and not necessarily where the pull request
    is: a commit an earlier interrupted resume stranded sits between the two,
    and a push pinned to the anchor would name a commit the publication never
    carried and be refused unmeasured. Pinned to the proved tip, a pull request
    somebody pushed to since is the moved remote the reading refuses on, and
    one somebody moves between that reading and this push rejects it instead of
    being overwritten. The failed-push recovery names none, and needs none: its
    commit was already measured against a publication whose head the approval
    records, and that recorded head is what its push is pinned to.

    `candidate` is the commit the CALLER read and is publishing as, where it
    read one. The timed-out recovery does: the same reading froze the commit
    it counted, and between that reading and the proof the gate takes the
    worktree is writable -- so a commit landing in the window would be
    measured, pushed, and receipted as the work this recovery placed. Named,
    the two are one decision and a checkout standing anywhere else refuses.
    The failed-push recovery names none: it read no head, and the commit it
    owes a push for is the one the approval on the record already identifies.

    The push is named and pinned by what the gate handed back, and the debt it
    pays is spent on it: an approval that outlives the publication it was
    recorded for freezes this branch out of the pre-tick base refresh with the
    recovery that would have dropped it already finished.

    The round rides that same write and is counted NOWHERE else here, which is
    what makes a recovery that runs twice count once. This tick has no run
    behind it, so the value it would compute is read off the counter itself --
    and a retry over a publication that is already settled would read a
    counter the tick which settled it has already moved. The gate is silent on
    exactly that reading, so leaving the count to it is what ties the round to
    the push that earned it rather than to the poll that noticed.

    A verified report recorded for the commit is asked again before the retry
    pushes it (`report_settlement._holds_the_push`): it was read when it was
    recorded, and the comment it names can have moved since the push that
    failed -- pushed on that earlier reading, the work goes out under a
    report the settlement then stands down on.

    WHICH round is `rounds`', not this owner's. A publication an `in_review`
    requirements edit already reset the budget for spends none of it: the park
    this retry is clearing is what delayed that same publication, so counting
    it here would leave an edit whose push landed a tick late one round short
    of the edit whose push landed at once. Every other park leaves a commit no
    reviewer has read, which is the event the count is for.
    """
    if _report_settlement._holds_the_push(gate.gh, gate.issue, gate.state):
        gate.gh.write_pinned_state(gate.issue, gate.state)
        return _state._OUTCOME_HELD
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
      * ``"stuck"`` -- the underlying condition has not resolved; caller
        leaves the park flags in place and returns silently, and the fixing
        stage's worktree-drift reroute may still read the park as a base
        advance nobody synced.
      * ``"unsettled"`` -- the reading of the BRANCH is what withheld the
        clear, so the park stands and nothing may reinterpret it. A timeout
        whose branch nothing could PLACE answers here: this retry produced
        nothing of its own, and clearing over a reading that could not be
        taken would hand the next reviewer a checkout nobody read. So does a
        drift park standing over a commit the pull request has not got, since
        clearing there drops the edit's obligation with it -- and a reroute
        taken over either publishes that checkout with no debt staged for it.
      * ``"held"`` -- the publication seam held the candidate this retry was
        about, which ends the recovery tick, and the recovery has already
        written the pinned state that hold left (`_publish_recovered_fix`).
        That is all the caller may conclude: among others the seam parked the
        issue, handed it to the adjudication, held the handoff behind a push
        that landed, or refused work no report describes. So the caller
        clears nothing, announces nothing, and moves no label: a follow-up
        would say a recovery happened and a relabel would move the issue off
        the state the tick ended on. The refusal over unreported work
        (`developer_report_unreported_work`) publishes nothing: the pull
        request head stays where it was, the recovery's write records the
        debt, and the park is left standing.
      * ``"cleared"`` -- the park can be cleared, and the branch carries
        nothing the pull request is short of (reviewer-only crash, or a
        dev-timeout that produced no commit over a branch in sync). Caller
        clears the flags and stays on `validating` so the reviewer reruns.
      * ``"pushed"`` -- a dev fix was finished off during recovery
        (a deferred push of `push_failed`, the trailing push of an
        `agent_timeout` that had committed before being killed, or a commit
        an earlier interrupted resume stranded on the branch a timeout that
        committed nothing was standing on).
        Caller clears the flags, resets stale approval state, and
        stays on `validating` so the reviewer re-evaluates the new
        head.

    Must not spawn the agent or post issue/PR comments -- the caller owns
    the visible side of the recovery so a still-stuck tick produces no
    churn.

    The helper IS allowed to update review-round bookkeeping when a fix
    landed during recovery (e.g. an agent_timeout where the dev had
    actually committed before timing out, and we finish the push here).
    Callers should not mutate the round themselves; this is the only
    write path while the park flags are still set.

    The two parks that touch git read the tree, fetch through it, and can
    clear over what it says -- a timed-out fix the pull request already
    carries clears without reaching the push seam's own proof -- so the
    record's branch and the tree at the issue's path are admitted before
    either, as that seam would prove them (`creation._retained_checkout`,
    detached in the middle of rebasing exactly that branch included). A
    refusal (`naming.BranchRefused`) leaves the park, the record, and the
    thread as they stand; a checkout that is gone is stuck.
    """
    park_reason = state.get(_state._PARK_REASON)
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
    """True when this park episode's follow-up is already on the thread.

    Read rather than remembered: a tick whose pinned write failed after
    GitHub accepted the comment leaves no local trace of it, so the thread
    past `last_action_comment_id` is the only record that survives. Scoped to
    the episode by that same watermark -- the id of the mention this park was
    filed with -- so an older follow-up sitting below it cannot silence a
    later park's.
    """
    watermark = state.get(_LAST_ACTION_COMMENT_ID)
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

    `last_action_comment_id` is the evidence that a HITL mention was posted:
    `_park_awaiting_human` stamps it at the comment it just left, so a park
    carrying none never pinged anybody and closing a loop nobody was in would
    be pure churn. The text carries no @mention for the same reason -- the
    point is to retire the alarming last word on the thread, not to notify a
    second time.

    Returns None for a reason/outcome pair `_RECOVERY_DETAILS` does not name,
    so a park reason added to `_VALIDATING_TRANSIENT_PARK_REASONS` later
    stays silent until someone writes the sentence that describes it, and None
    again when `_episode_already_announced` finds this episode's follow-up
    already posted. The thread read runs last, so only a tick that has both a
    mention to retire and words for what healed pays for it.
    """
    if state.get(_LAST_ACTION_COMMENT_ID) is None:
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
