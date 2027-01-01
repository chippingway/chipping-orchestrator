# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A persisted change request handed to the one developer it owes, and whether that launch is still owed.

Each request a handoff makes -- the post, the commit recording it handed, the
relabel -- is long enough for another road to move what the change request
stands on, so it is held to that again behind the post, ahead of the relabel,
and right before the launch. What each hold answers, and what the run ledger
says of a launch, is in `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.agents.models import is_shutdown_sweep_interrupted
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.github import PinnedState, client as _client
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    pinned_commit_models as _commit_models,
    report_commits as _commits,
    review_subjects as _review_subjects,
    review_verdict_records as _verdict_records,
    run_ledger as _run_ledger,
    run_ledger_models as _run_ledger_models,
    run_ledger_values as _run_ledger_values,
)
from orchestrator.workflow.stages.implementing import developer_run as _developer_run, worktree as _dev_worktree
from orchestrator.workflow.stages.validating import (
    feedback_posts as _feedback_posts,
    models as _models,
    requested_changes as _requested_changes,
    review_claims as _claims,
    review_coverage as _review_coverage,
    review_launch_hold as _launch_hold,
    review_verdicts as _verdicts,
    review_writes as _review_writes,
)
from orchestrator.workflow.state import WorkflowLabel, stage_name

log = logging.getLogger("orchestrator.workflow")

# The run ledger a handed request's launch is read off (`HandedLaunch.owed`).
RUN_LEDGER = frozenset((
    _run_ledger_values.AGENT_RUNS_USED,
    _pinned_keys.ISSUE_AGENT_RUNS,
    _run_ledger_values.AGENT_RUN_RESERVATION,
    _run_ledger_values.AGENT_RUN_FINGERPRINT,
    *_run_ledger_values.OWED_START_FIELDS,
))

# The verdict, and the feedback anchor written beside it as handed.
_ANCHORED = frozenset((_pinned_keys.REVIEW_RETURNED_VERDICT, _pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID))

# The handoff: the verdict written as handed at the run count it found, beside
# the anchor of its post. A run charged meanwhile is a count the record would
# misstate, and an anchor another road wrote is not this post's to replace.
_HANDOFF = _commits.ReportWrite(
    owned=_ANCHORED,
    decided_on=_review_writes.VERDICT_STANDS_ON | _ANCHORED | RUN_LEDGER | _review_writes._PARK_FLAGS,
)

# A request dropped as its subject or its evidence moved before its developer
# was launched. The start of the launch it owes, recorded meanwhile, is that
# developer launched, so it refuses the drop.
_DROP = _commits.ReportWrite(
    owned=_ANCHORED,
    decided_on=_review_writes.VERDICT_STANDS_ON | _ANCHORED | _run_ledger_values.OWED_START_FIELDS,
)

# A request retired as its developer was launched, whatever its subject moved to.
_RETIRE = _commits.ReportWrite(
    owned=frozenset((_pinned_keys.REVIEW_RETURNED_VERDICT,)),
    decided_on=_run_ledger_values.OWED_START_FIELDS | {_pinned_keys.REVIEW_RETURNED_VERDICT},
)

# What the handoff's preparation answers where the comment has no room for
# the request at its handoff and its launch's charge beside it.
_NO_ROOM = "no room for the change request at its handoff"


def hands_the_request_over(
    gh: _client.GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: PinnedState,
    decision: _models._ReviewerDecision,
) -> None:
    """Hand a persisted change request to its developer through the decision it was returned as, in that tick.

    For a caller that has just held it to what stands; `state` is the pinned
    comment as that caller last read or wrote it. Only a change request is
    handed to a developer, and only through the decision it was persisted
    from (`ReturnedVerdict.said`), on the pull request its subject names.
    Anything else hands nothing over. The verdict this road holds is the one
    `state` carries as it starts, so a verdict another road put in its place
    meanwhile is never the one it drops.
    """
    run = decision.run
    returned = (run.round_n, decision.verdict, run.subject.recorded(), decision.feedback)
    owned = _verdicts.read_returned_verdict(state)
    ours = owned is not None and owned.said() == returned
    on_its_own = (decision.verdict, run.pr_number) == (_verdict_records.CHANGES_REQUESTED, run.subject.pr_number)
    if ours and on_its_own:
        _dev_worktree._admitted_resume(spec, issue, state)
        _hands_it_off(_models._RequestedChanges(
            gh, spec, issue, state, run.wt, run.round_n, run.pr_number, decision.feedback, decision.findings,
        ), owned)
        return
    log.warning(
        "issue=#%d carries no change request its reviewer's run on PR #%s "
        "could hand over; handing nothing", issue.number, run.pr_number,
    )


def hands_the_waiting_request_over(
    gh: _client.GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: PinnedState,
) -> None:
    """Hand the change request the pinned comment has waiting to its developer, on a later tick holding no decision.

    `state` is the pinned comment as the caller last
    read or wrote it. The process keeps nothing between ticks, so the request
    is handed over from the record alone -- its round, its feedback, and the
    pull request its subject names -- in the checkout the issue's developer
    resumes in, restored only once the handoff has held the request to what
    stands (`_hands_it_off`). Anything but a change request waiting hands
    nothing over.
    """
    owned = _verdicts.read_returned_verdict(state)
    if owned is None or owned.verdict != _verdict_records.CHANGES_REQUESTED:
        log.info(
            "issue=#%d has no change request of its reviewer's waiting to hand "
            "over; handing nothing", issue.number,
        )
        return
    launch = HandedLaunch.of(gh, spec, issue, state, owned)
    _hands_it_off(launch.context, owned, restores=True)


def _hands_it_off(
    context: _models._RequestedChanges, owned: _verdict_records.ReturnedVerdict, *, restores: bool = False,
) -> None:
    """Hand `owned` off behind its posted feedback, or find where that handoff got to, then relabel and launch.

    One already handed is not posted again. The relabel is made only where the
    launch it announces would be made now (`HandedLaunch.stands`): over one
    already ruled out it would leave the issue on `workflow:fixing` with nobody
    launched. `restores` is a later tick's handoff, holding no decision:
    `context` names the issue's checkout where it stands, restored only behind
    that relabel (`_launches_the_developer`), and its feedback post is looked
    for on the pull request before it is made (`requested_changes.
    _post_reviewer_feedback`), since an earlier tick may have made it and
    never learned its id.

    Nothing at all is done under a park `context.state` shows standing: a human
    answers it, and feedback posted under it, or a developer launched, would
    answer nobody's ask.

    Both callers have admitted the branch and checkout the developer would be
    handed first (`implementing/worktree._admitted_resume`).
    """
    gh, issue = context.gh, context.issue
    if context.state.get(_pinned_keys.AWAITING_HUMAN):
        log.warning(
            "issue=#%d a park stands on its pinned comment; posting, relabelling, "
            "and launching nothing for its reviewer's change request under it", issue.number,
        )
        return
    handed = owned
    if owned.handed is None:
        handed = _hands_off(context, owned, finds=restores)
        if handed is None:
            return
    else:
        log.info(
            "issue=#%d finds its reviewer's change request already posted and "
            "anchored; resuming that handoff", issue.number,
        )
    if HandedLaunch(context, handed).stands():
        # Already on it -- the fixing stage's own recovery -- the label is where
        # the launch needs it, and writing it again would announce a stage entry
        # nothing made, and could refuse the launch over a write it never needed.
        if gh.workflow_label(issue) != WorkflowLabel.FIXING:
            gh.set_workflow_label(issue, WorkflowLabel.FIXING)
        _launches_the_developer(context, handed, restores=restores)


def _hands_off(
    context: _models._RequestedChanges, owned: _verdict_records.ReturnedVerdict, *, finds: bool,
) -> _verdict_records.ReturnedVerdict | None:
    """Post the reviewer's feedback, hold the request to what stands behind it, and commit it handed; or None to stop.

    The handoff is prepared before anything is posted: the comment read
    afresh, what the tick staged laid over it, has to be one its commit would
    land on, with room for the request at its widest handoff and the launch's
    charge beside it (`review_verdicts.fits_beside`).

    Only a post identified by the id it landed as goes on: that id is the
    anchor the handoff is written beside, so a post that failed, and one that
    left no id, hold the verdict unhanded with nothing written. `finds` is as
    `requested_changes._post_reviewer_feedback` takes it. The request is then held to what it
    stands on (`_still_stands`), against the comment the post was made over: the ledger entry
    it staged is this road's own. The post stages
    no anchor: that goes down only with the handoff behind this reading
    (`review_verdicts.hands_off`), so a drop here keeps whatever anchor the
    comment carries -- one another road wrote meanwhile included -- rather
    than writing this road's over it.

    The handoff itself is a guarded commit captured over that reading
    (`_HANDOFF`), and held to the room its preparation was, over the very
    candidate it sends. Refused or never confirmed, it answers None as well.
    """
    commit = _commits.ReportCommit(context.gh, context.issue, context.state)
    posted_over = commit.staging()
    handoff = _HANDOFF.admitting(
        lambda candidate: None if _verdicts.fits_beside(candidate, owned, None) else _NO_ROOM,
    )
    if commit.prepares(posted_over, handoff).status is not _commit_models.CommitStatus.PREPARED:
        log.warning(
            "issue=#%d its pinned comment would not take its reviewer's change "
            "request as handed; posting nothing on PR #%s", context.issue.number, context.pr_number,
        )
        return None
    posted = _requested_changes._post_reviewer_feedback(context, owned, finds=finds)
    if posted is None:
        log.warning(
            "issue=#%d holding its reviewer's change request until its feedback "
            "is posted on PR #%s under an id the handoff can anchor",
            context.issue.number, context.pr_number,
        )
        return None
    if not _still_stands(context, owned, posted_over.state_data, None):
        return None
    _verdicts.hands_off(context.state, _run_ledger_values._runs_used(context.state), posted)
    handed = _verdicts.read_returned_verdict(context.state)
    handoff = _HANDOFF.admitting(
        lambda candidate: None if _verdicts.fits_beside(candidate, handed, None) else _NO_ROOM,
    )
    if not _review_writes.lands(context.gh, context.issue, context.state, handoff):
        return None
    return _verdicts.read_returned_verdict(context.state)


def _launches_the_developer(
    context: _models._RequestedChanges, handed: _verdict_records.ReturnedVerdict, *, restores: bool,
) -> None:
    """Launch the developer the change request `handed` owes, over what stands as it is launched.

    Held once more to what stands (`HandedLaunch.stands`): the run's writes are
    composed over the state in hand, and over older records would put those
    back over the newer. Where `restores`, the checkout the developer resumes
    in is restored first -- a request of its own, which that last check reads
    behind.
    """
    if restores:
        restored = _dev_worktree._ensure_resume_worktree(context.spec, context.issue, context.state)
        context = context.in_checkout(restored)
    launch = HandedLaunch(context, handed)
    if not launch.stands():
        return
    owed = _launch_hold.owed_launch(context, handed, launch.owed)
    attempt = _requested_changes._run_requested_fix(
        context, owed=owed, findings=_feedback_posts.delivered(handed, context.findings),
    )
    if launch.retires(attempt):
        _requested_changes._finish_requested_fix(context, attempt, handed)

class HandedLaunch:
    """The developer launch one handed change request owes: whether it stands, and whether it is owed.

    `context` is what the request hands its developer, which `of` builds over
    the issue's checkout where it stands, nothing restored or created.
    """

    def __init__(self, context: _models._RequestedChanges, handed: _verdict_records.ReturnedVerdict) -> None:
        self.context = context
        self.handed = handed

    @classmethod
    def of(
        cls,
        gh: _client.GitHubClient,
        spec: config.RepoSpec,
        issue: Issue,
        state: PinnedState,
        handed: _verdict_records.ReturnedVerdict,
    ) -> HandedLaunch:
        """The launch `handed` owes, on the pull request its subject names, handing on its findings as shown.

        `handed` is kept exactly as read -- the handoff, the launch hold, and
        every drop compare the pinned record against it.

        The branch and the checkout the launch hands on
        are admitted first, reading only (`implementing/worktree.
        _admitted_resume`), and a refusal raises `naming.BranchRefused` with
        the comment exactly as it reads.
        """
        _dev_worktree._admitted_resume(spec, issue, state)
        return cls(_models._RequestedChanges(
            gh, spec, issue, state,
            wt=_worktree_paths._worktree_path(spec, issue.number),
            round_n=handed.round_n,
            pr_number=_review_subjects.ReviewSubject.identity_recorded_in(handed.subject)[0],
            feedback=handed.feedback,
        ), handed)

    def stands(self) -> bool:
        """Whether the launch this request owes is still this road's to make, over the comment read again.

        The start of the developer the request owes, recorded at the count it
        was handed at with no replacement owed for it
        (`run_ledger.owed_start_stands`), is that developer's launch, whoever
        made it, so its retirement is attempted (`_RETIRE`) rather than the
        verdict handed to a second developer: asked of the reading in hand first, before the
        subject is, since that developer's own push moves the head, and a
        request dropped as a moved subject would take with it the anchor that
        developer's replay needs; and asked again of the comment read behind
        the subject (`_still_stands`), since the run circuit counts a start
        carried onto the state in hand as the caller's own.

        That reading has to rule out every other start of this launch too
        (`owed`), and to carry the anchor a failed run's `/orchestrator
        continue` replays, naming the post the verdict records
        (`ReturnedVerdict.anchor`). Held for either, nothing is written.
        """
        context, handed = self.context, self.handed
        state = context.state
        stood = not _run_ledger.owed_start_stands(state, handed.handed) and _still_stands(
            context, handed, dict(state.state_data), handed.anchor,
        )
        if _run_ledger.owed_start_stands(state, handed.handed):
            log.info(
                "issue=#%d the developer its reviewer's change request was handed to "
                "was already launched; retiring the verdict", context.issue.number,
            )
            if _verdicts.drops_the_verdict(state, only=handed):
                _review_writes.lands(context.gh, context.issue, state, _RETIRE)
            return False
        if stood and not self.owed():
            log.warning(
                "issue=#%d its run ledger shows a start of the developer its "
                "reviewer's change request owes that it cannot tell from that "
                "launch; holding the handoff rather than launching a second one",
                context.issue.number,
            )
            return False
        # Read as the fixing stage's replay reads it: a float or a flag spelled
        # over the same number is an anchor that replay refuses. A verdict
        # naming no post vouches for no pinned anchor, not even none.
        anchor = _pinned_values.as_recorded_number(state.get(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID))
        if not stood or (handed.anchor is not None and anchor == handed.anchor):
            return stood
        log.warning(
            "issue=#%d its reviewer's change request was handed beside feedback "
            "comment %s and the pinned anchor names %r; holding the handoff rather "
            "than launching a developer no failed run could replay that feedback to",
            context.issue.number, handed.anchor, state.get(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID),
        )
        return False

    def may_have_run(self, reading: PinnedState | None = None) -> bool:
        """Whether the developer this request owes may have run, so the branch may hold work no report describes.

        A launch no longer owed may have, and so may one owed again only as
        the replacement for a session lost after it started
        (`run_ledger.replacement_owed`): that session may have committed
        before it failed. Asked of `reading`, or of the state in hand where
        there is none, as `owed` is.
        """
        state = self.context.state if reading is None else reading
        return _run_ledger.replacement_owed(state, self.handed.handed) or not self.owed(reading)

    def owed(self, reading: PinnedState | None = None) -> bool:
        """Whether the run ledger on `reading` rules out every start of this launch, so it is still owed.

        Asked of `reading`, or of the state in hand where there is none. False
        wherever the ledger may hold this developer's start, or cannot rule one
        out, save one whose session a pending replacement records as lost. A
        charge under no fingerprint a reader takes rules none out, RESERVED
        included, since the run circuit cannot honor that for this launch and
        would charge it again. "Pinned state" lists the cases.
        """
        state = self.context.state if reading is None else reading
        at = self.handed.handed
        started = _run_ledger_values._owed_started(state)
        if state.carries(_run_ledger_values.AGENT_RUN_OWED_STARTED) and (
            started is None or started > at or _run_ledger.owed_start_stands(state, at)
        ):
            return False
        if _run_ledger_values._runs_used(state) < at:
            return False
        if not state.carries(_run_ledger_values.AGENT_RUN_RESERVATION):
            return True
        named = _run_ledger_values._fingerprint(state)
        this_launch = _developer_run._first_launch_fingerprint(state, stage_name(WorkflowLabel.FIXING))
        return named is not None and (
            named != this_launch
            or _run_ledger_values._reservation(state) is _run_ledger_models.RunPhase.RESERVED
        )

    def retires(self, attempt: _models._AwaitingDevAttempt) -> bool:
        """Prepare this request's retirement behind its launch's run, writing nothing; whether to finish on its result.

        Behind that run the verdict is dropped only in a write that records what the run left.
        Prepared here first, over the comment read afresh; where that is refused, the tick's state
        is withheld as `ReportCommit.withholds` says. A run that wrote nothing to answer -- paused
        live, killed by the shutdown sweep, or refused at the run circuit --
        retires nothing, and its result is left to write nothing as well.
        """
        if attempt.paused or is_shutdown_sweep_interrupted(attempt.run.agent_result):
            return True
        context = self.context
        commit = _commits.ReportCommit(context.gh, context.issue, context.state)
        staged = commit.staging()
        _verdicts.drops_the_verdict(staged, only=self.handed)
        prepared = commit.prepares(staged, _review_writes.ANSWERED)
        return prepared.status is _commit_models.CommitStatus.PREPARED


def _still_stands(
    context: _models._RequestedChanges,
    held: _verdict_records.ReturnedVerdict,
    measured_over: dict,
    anchored: int | None,
) -> bool:
    """Whether the subject and the evidence `held` stands on still stand, and no park stands over them.

    The comment is read again against `measured_over`, the comment the state
    in hand was last read or written as, behind the subject resolved again
    (`review_coverage._verdict_still_stands`), and the claim is judged over
    that reading. A proved move, or a claim that no longer reads settled, drops
    the request in a guarded commit captured over that reading (`_DROP`), and
    only the verdict this road holds, since one another road put in its place is
    that road's to finish. The feedback's anchor goes with it where it still
    names `anchored`, the post this road's handoff wrote it for: a later park's
    retry replaying it would hand a developer a review of work the pull request
    no longer carries -- only where this road's verdict was the one dropped: a
    verdict another road put in its place may record that very post as its own
    anchor, which is that road's to keep. Nothing is dropped where the start of
    the developer `held` owes is recorded, for the reason `HandedLaunch.stands`
    gives.

    The request waits as it was where the comment would not read, where its
    records stand and the subject would not read, and where all of it stands
    and that reading shows a park.
    """
    state = context.state
    stood = _review_coverage._verdict_still_stands(context.gh, context.issue, state, held.subject, measured_over)
    if stood and held.evidence is not None:
        stood = _claims.claim_standing(state, held.evidence) is _claims.ClaimStanding.SETTLED
    launched = _run_ledger.owed_start_stands(state, held.handed)
    if stood is False and not launched:
        log.info(
            "issue=#%d the subject, or the evidence, its reviewer's change request "
            "stands on moved before its developer was launched; dropping the verdict",
            context.issue.number,
        )
        dropped = _verdicts.drops_the_verdict(state, only=held)
        if dropped and anchored is not None and state.get(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID) == anchored:
            state.set(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID, None)
        _review_writes.lands(context.gh, context.issue, state, _DROP)
    if stood and state.get(_pinned_keys.AWAITING_HUMAN):
        log.warning(
            "issue=#%d a park stands on its pinned comment behind its reviewer's "
            "change request; holding the request for the reply that park waits on",
            context.issue.number,
        )
        return False
    return bool(stood)
