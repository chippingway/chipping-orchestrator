# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Finish a reviewer's verdict an earlier tick persisted and never disposed of.

The verdict names the round its reviewer ran as, and nothing here runs a second
reviewer or counts the first one again. What finishes, drops, parks, or holds a verdict on
each label is in `docs/state-machine.md#pinned-state` ("Pinned state").

The two hooks that finish one build its launch through `review_handoffs.HandedLaunch.
of`, whose refusal comes ahead of every drop, anchor write-back, park, relabel,
and launch they make.
"""
from __future__ import annotations

import logging
from functools import partial

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    completion_state as _completion_state,
    prompt_context as _prompt_context,
    report_commits as _commits,
    report_delivery as _report_delivery,
    report_records as _records,
)
from orchestrator.workflow.stages.validating import (
    models as _models,
    review_comment as _review_comment,
    review_disposition as _disposition,
    review_handoffs as _handoffs,
    review_launch_park as _launch_park,
    review_report as _review_report,
    review_verdicts as _verdicts,
    review_writes as _review_writes,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# The write settling a tick a reply bought a fresh round on, the verdict the park outlived dropped in it.
_BOUGHT_ROUND = _commits.ReportWrite(
    owned=frozenset((_pinned_keys.REVIEW_RETURNED_VERDICT,)),
    decided_on=_review_writes._PARK_FLAGS | {_pinned_keys.REVIEW_RETURNED_VERDICT},
)

# The drop of a handed request whose developer may have run, decided on the run ledger that shows it too.
_LAUNCHED_DROP = _review_writes.DROP.deciding_on(*_handoffs.RUN_LEDGER)

# That drop where the branch carries work no report describes, riding the park that records its report debt.
_OWES_ITS_REPORT = _records.HandedRun(
    WorkflowLabel.FIXING,
    retires=((_pinned_keys.REVIEW_RETURNED_VERDICT, None),),
    decided_on=_LAUNCHED_DROP.decided_on,
)

# The write-back of a handed request's anchor something cleared. A park another
# road recorded is a human's to answer, and no launch is readied under it.
_ANCHOR_BACK = _commits.ReportWrite(
    owned=frozenset((_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID,)),
    decided_on=_review_writes.VERDICT_STANDS_ON | _review_writes._PARK_FLAGS | {
        _pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID,
    },
)

# The run a waiting verdict is finished through: no process was invoked for
# it, and nothing a disposition reads comes from its output -- the feedback a
# change request hands on is the persisted verdict's own.
_RESUMED_RUN = AgentResult(
    session_id=None,
    last_message="",
    exit_code=0,
    timed_out=False,
    stdout="",
    stderr="",
    invoked=False,
)


def settles_a_bought_round(
    gh: GitHubClient, issue: Issue, state: PinnedState, read: dict, held: bool,
) -> bool:
    """On a tick a reply cleared a park into a fresh round: whether the tick ends here rather than running that round.

    `read` is the pinned comment as the tick read it, and `held` whether the
    report hold stops the round. The round runs this tick only where the hold
    lets it and no verdict waits. Otherwise one guarded commit settles the
    tick (`_BOUGHT_ROUND`), captured over the comment read afresh against
    `read` (`review_comment._records_stand`): this tick's own moves -- the cleared park
    and the round the reply bought -- are kept, save a park another road recorded there
    (`review_comment._Reread.parks_anew`) and a `reviewer_cyber_policy` one
    (`state._keeps_the_flagged_park`), each kept as the comment holds it. The verdict
    the park outlived is dropped in that write, only where the comment still carries it.
    Nothing is written where the comment will not read, or `parks_anew` cannot tell; the
    next tick answers the reply again.
    """
    waiting = _verdicts.read_returned_verdict(state)
    if not held and waiting is None:
        return False
    ours = _comments._orchestrator_ids(state)
    reread = _review_comment._records_stand(gh, issue, state, read)
    if reread is None:
        return True
    # What another road posted meanwhile is in the ledger that reading merged
    # onto `state`, and nowhere in `ours`.
    parked = reread.parks_anew(gh, issue, read, _comments._orchestrator_ids(state) - ours)
    if parked is None:
        return True
    if parked:
        log.warning(
            "issue=#%d another road parked it, or moved its park, while the round "
            "its reply bought was settled; keeping that park as it was written", issue.number,
        )
        reread.keeps_the_park(state)
    else:
        reread.keeps_the_flagged_park(state)
    if _verdicts.drops_the_verdict(state, only=waiting):
        log.info(
            "issue=#%d drops the reviewer verdict it had waiting: a reply to its "
            "park bought a fresh round", issue.number,
        )
    _review_writes.lands(gh, issue, state, _BOUGHT_ROUND)
    return True


def resumes_a_returned_verdict(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
) -> bool:
    """On `workflow:validating`, finish the verdict this issue has waiting; whether this tick is over.

    False where there is none to finish -- a record no reader takes is none,
    and is left as it stands. One dropped or held ends the tick. A handed one
    whose launch is not owed is dropped rather than finished, over its subject
    resolved again and where its branch stands (`_drops_it`).
    """
    waiting = _verdicts.read_returned_verdict(state)
    if waiting is None:
        return False
    launch = _handoffs.HandedLaunch.of(gh, spec, issue, state, waiting)
    if waiting.handed is not None and launch.owed():
        return _hands_over(launch)
    held, run = _resumed_run(launch)
    if run is None:
        return held
    if waiting.handed is None:
        # Restored only behind the subject: a verdict whose subject moved is
        # dropped over GitHub's readings alone, so a checkout that will not
        # restore never keeps a stale verdict pinned.
        wt = _worktree_creation._ensure_worktree(
            spec, issue.number, branch=_naming._resolve_branch_name(state, spec, issue.number),
        )
        _disposition.finishes_the_verdict(gh, spec, issue, state, run.in_checkout(wt))
        return True
    log.info(
        "issue=#%d drops the reviewer verdict it had waiting: the developer "
        "it was handed to may have run", issue.number,
    )
    _drops_it(launch, launched=True)
    return True


def finishes_a_handed_request(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
) -> bool:
    """On `workflow:fixing`, launch the developer a handed change request never reached; whether this tick is over.

    False where there is nothing to hand -- no verdict, or one never handed --
    and while a park stands, the run circuit's over a spent allowance it refused this launch on, say: the
    stage's own road runs then, and a park's own dispatch answers the reply it waits on. One whose launch
    is not owed is dropped where it moved on (`_drops_it`), handed to its park where it did not
    (`review_launch_park.parks`), and held with nothing written where that would not read.

    A captured completion nothing has decided yet -- pending, or claimed in a
    shape nobody can read -- holds the tick with nothing written, ahead of all
    of it: it may be the very run this request's launch made, whose report
    the dispatcher's recovery finishes (`fixing/captured_fixes`), and a
    request dropped or launched again beside it would lose that report or pay
    for it twice.
    """
    if _completion_state.unresolved(state):
        log.warning(
            "issue=#%d holds a captured developer completion nothing has decided; leaving its handed "
            "change request for the recovery to finish", issue.number,
        )
        return True
    handed = _verdicts.read_returned_verdict(state)
    if handed is None or handed.handed is None or state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    launch = _handoffs.HandedLaunch.of(gh, spec, issue, state, handed)
    if launch.owed():
        return _hands_over(launch)
    if _resumed_run(launch)[1] is None:
        return True
    moved_on = partial(_launch_park.has_moved_on, launch)
    moved, branch = moved_on()
    if moved is None:
        log.warning(
            "issue=#%d could not read where the branch stands for the developer its "
            "handed change request owed, which may have run; holding the verdict",
            issue.number,
        )
    elif moved:
        log.info(
            "issue=#%d the developer its handed change request owed may have run "
            "and left work, or its claim moved; dropping the verdict for the stage's road",
            issue.number,
        )
        _drops_it(
            launch,
            launched=True,
            stranded=None if branch is None else bool(branch.stranded),
        )
    else:
        _launch_park.parks(launch, moved_on)
    return True


def _hands_over(launch: _handoffs.HandedLaunch) -> bool:
    """Relabel and launch the one developer `launch` owes, its lost anchor written back first; whether the tick is over.

    The anchor is written back only once the subject the request stands on is
    established, since that write is the first this road makes: a subject or
    thread nobody could read holds the tick with nothing written, and a moved
    one goes to `_drops_it` (`_resumed_run`). Nothing is handed over where
    `_writes_the_anchor_back` answers no.

    A replacement owed for a session lost after its launch started
    (`HandedLaunch.may_have_run`) is resolved against its subject first, and
    its branch is then read alone: a reading that did not return holds the
    verdict with nothing written, and one that leaves the branch short of
    `settled` (`stranded._StrandedEvidence`) goes to `_drops_it`.
    """
    context, handed = launch.context, launch.handed
    cleared = (
        handed.anchor is not None
        and context.state.get(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID) is None
    )
    if cleared or launch.may_have_run():
        resolved = _resumed_run(launch)
        if resolved[1] is None:
            return resolved[0]
    if launch.may_have_run():
        branch = _launch_park.has_moved_on(launch, claimed=False)[1]
        if branch.unread:
            log.warning(
                "issue=#%d could not read where the branch stands for the lost developer session "
                "its handed change request owes a replacement for; holding the verdict", context.issue.number,
            )
            return True
        if not branch.settled:
            _drops_it(launch, launched=True, stranded=bool(branch.stranded))
            return True
    if cleared and not _writes_the_anchor_back(launch):
        return True
    log.info(
        "issue=#%d hands its waiting change request to the developer it owes, "
        "without a second reviewer", context.issue.number,
    )
    _handoffs.hands_the_waiting_request_over(context.gh, context.spec, context.issue, context.state)
    return True


def _writes_the_anchor_back(launch: _handoffs.HandedLaunch) -> bool:
    """Write back the feedback anchor `launch`'s request records, over the comment read again; whether to hand over.

    The comment is read against the state in hand (`review_comment.
    _records_stand`): one that will not read, or whose records moved -- a
    verdict another road put in this one's place, say -- hands nothing over,
    and the next tick reads it as it stands; so does one showing a park, which
    is a human's to answer. An anchor that reading carries is another road's,
    and the handoff's to judge, so nothing is
    written over it. A cleared one is written back from the verdict's own in
    a guarded commit (`_ANCHOR_BACK`) captured over that reading.
    """
    context = launch.context
    reread = _review_comment._records_stand(
        context.gh, context.issue, context.state, dict(context.state.state_data), persisted=True,
    )
    if reread is None or not reread.stood:
        return False
    if context.state.get(_pinned_keys.AWAITING_HUMAN):
        log.warning(
            "issue=#%d a park stands on its pinned comment; writing back no "
            "feedback anchor and handing nothing over under it", context.issue.number,
        )
        return False
    if context.state.get(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID) is not None:
        return True
    log.info(
        "issue=#%d writes back the feedback anchor its handed change "
        "request records, comment %s", context.issue.number, launch.handed.anchor,
    )
    context.state.set(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID, launch.handed.anchor)
    return _review_writes.lands(context.gh, context.issue, context.state, _ANCHOR_BACK)


def _drops_it(
    launch: _handoffs.HandedLaunch, *, launched: bool = False, stranded: bool | None = None,
) -> None:
    """Drop the verdict `launch` was built over for good, in a guarded commit over the comment read afresh.

    Staged on the state in hand instead, the drop would ride whatever write came
    behind it, and put `null` back over a verdict another road recorded in its
    place meanwhile. So the comment is read again and committed with nothing
    of this tick's in it but the drop (`review_writes.DROP`). Nothing is
    written where it will not read, where it carries another verdict than the
    one `launch` holds, or where a record the drop is decided on moves before
    the commit lands.

    `launched` is a drop that rests on the run ledger showing the launch the
    request owes may have run (`HandedLaunch.may_have_run`). That reading has
    to show it still, and the commit is decided on that ledger too
    (`_LAUNCHED_DROP`): a launch owed there again drops nothing, while a lost
    session's replacement owed there is a launch that may have run.

    A handed request whose launch the ledger in hand shows may have run
    (`HandedLaunch.may_have_run`) is dropped only over where its branch stands, read once before the comment
    is read again (`review_launch_park.has_moved_on`, asking the branch
    alone) -- or `stranded`, where the caller's own reading of it already
    said whether the branch carries a commit its pull request has not got. A
    reading that did not return (`stranded._StrandedEvidence.unread`) writes
    nothing. An unpublished commit may be the developer's fix,
    and the request the only record that it is: so the request is retired
    only in the park that records the report that work owes
    (`report_delivery.parks_the_unreported_work`), the drop riding that park's own
    guarded commit (`_OWES_ITS_REPORT`), so neither lands without the other. That park's
    preparation reads the comment afresh in place of the drop's own reread.
    """
    context = launch.context
    if stranded is None and launch.handed.handed is not None and launch.may_have_run():
        branch = _launch_park.has_moved_on(launch, claimed=False)[1]
        if branch.unread:
            log.warning(
                "issue=#%d could not read where the branch stands for the developer "
                "its handed change request owed, which may have run; holding the verdict",
                context.issue.number,
            )
            return
        stranded = bool(branch.stranded)
    if stranded:
        log.warning(
            "issue=#%d the branch carries a commit its pull request has not got, which the "
            "developer its handed change request owed may have left; recording the report "
            "that work owes in the write retiring the verdict", context.issue.number,
        )
        _report_delivery.parks_the_unreported_work(
            _commits.ReportCommit(context.gh, context.issue, context.state), _OWES_ITS_REPORT,
        )
        return
    fresh = _review_comment._read(
        context.gh, context.issue, context.state, "drop the reviewer verdict it had waiting",
    )
    if fresh is None:
        return
    if launched and not launch.may_have_run(fresh):
        log.info(
            "issue=#%d the run ledger read afresh owes the developer launch its "
            "handed change request may have run; dropping nothing", context.issue.number,
        )
        return
    if _verdicts.drops_the_verdict(fresh, only=launch.handed):
        _review_writes.lands(
            context.gh, context.issue, fresh, _LAUNCHED_DROP if launched else _review_writes.DROP,
        )


def _resumed_run(launch: _handoffs.HandedLaunch) -> tuple[bool, _models._ReviewerRun | None]:
    """Whether the tick ends here, and the run `launch`'s verdict is finished through where it does not.

    The run is rebuilt over the subject standing now, in the checkout `launch`
    would hand its developer. `(False, run)` where that is the subject the
    verdict records, and `(True, None)` otherwise: a reading could not be
    taken, or the comment moved what `_resolved_over` watches, which writes
    nothing, or the subject moved or is refused, which goes to `_drops_it`.
    """
    context = launch.context
    # The requirements are read off the issue fetched afresh, as
    # `review_coverage._fresh_requirements` reads them.
    try:
        delivered = _prompt_context._delivered_thread(
            context.gh, context.gh.get_issue(context.issue.number), context.state,
        )
    except Exception:
        log.exception(
            "issue=#%d could not read the issue or its thread to resolve the "
            "subject its waiting reviewer verdict is about; holding the verdict",
            context.issue.number,
        )
        return True, None
    subject, refusal = _review_report._reads_the_subject(
        context.gh, context.issue, context.state, context.state.get(_pinned_keys.PR_NUMBER),
        delivered.requirements_revision or "",
    )
    if subject is None and not refusal:
        return True, None
    if subject is None or subject.recorded() != launch.handed.subject:
        log.info(
            "issue=#%d the subject its waiting reviewer verdict is about no "
            "longer stands; dropping it for a fresh review", context.issue.number,
        )
        _drops_it(launch)
        return True, None
    resolved_over = _review_comment._resolved_over(
        context.gh, context.issue, context.state, "finish the reviewer verdict it has waiting",
    )
    if resolved_over is None:
        return True, None
    return False, _models._ReviewerRun(
        wt=context.wt,
        round_n=launch.handed.round_n,
        pr_number=context.state.get(_pinned_keys.PR_NUMBER),
        agent_result=_RESUMED_RUN,
        delivery=delivered,
        subject=subject,
        resolved_over=resolved_over,
    )
