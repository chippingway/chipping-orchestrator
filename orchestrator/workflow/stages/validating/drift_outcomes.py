# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Reading a drift resume, where a silent reply means something else.

Everywhere else in this stage a dev run that produced no commit is a question,
and the question park is the safe answer. A body-edit resume is the one place
that would be wrong: the prompt explicitly invites the dev to say the existing
work already satisfies the edit, so parking on that reply would stall an issue
whose only remaining problem is that nobody read the answer.

The `ACK:` marker is what separates the two, and it is required rather than
inferred. A generic non-empty no-commit reply is far more often a clarifying
question, and swallowing one as an acknowledgement would post a misleading
"existing work satisfies" note AND continue with `awaiting_human=False`,
stranding the real question with no one waiting on it.

A silent reply that ends on a report outcome is neither: the prompt asks for a
report whenever the report has to change to answer the edit, and a report needs
no commit to be delivered. So where the caller named what its resume was
handed, the report is recorded for the head the pull request carries and the
reply is routed as an acknowledgement -- and a commit this run made is held to
the same contract before the gate reads it. The caller binds what was recorded
once its own bookkeeping is written.

The disposition itself -- the timeout park, the reading of a silent reply, the
recording, the stranded-commit gate, the push -- is the one every fix road
shares (`fix_disposition`), so the routes cannot disagree about what a
publishable run is. This owner declares the road a drift resume comes down
(`_ROAD`): its route, the `ACK:` reading, the proof ahead of the report's
handoff and the withheld stranded commit `drift_reports` owns, and the words of
its unfinished-work park.

A resume that ends PARKED has not answered the edit at all, and the reply that
clears that park is the rest of this road rather than an ordinary fix: the
report the edit is owed is the one that reply writes. So the claim goes down
beside the park, for the resume on the other side of it to read, and comes off
the moment an outcome answers the edit -- with the fresh review budget a
hand-back recorded for a publication that has now happened. It is written for a
caller that named what its resume was handed, since only such a caller holds
the reply to the report contract on the far side of the park -- and only on the
two review routes, whose park `validating` answers. A park `resolving_conflict`
takes is answered by that stage's own reply road, which reads the report the
issue owes for itself and carries a question or a timeout that owes none back
into the resolution it interrupted; a claim written there is one nothing would
read or clear until some later, unrelated park on `validating`.
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import guards as _guards, report_delivery as _report_delivery
from orchestrator.workflow.stages.validating import (
    drift_reports as _drift_reports,
    fix_disposition as _disposition,
    models as _models,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel

# The routes whose park `validating` answers as the rest of the drift resume
# that took it -- its own, and `in_review`'s, which hands the park back there.
_CONTINUED_PAST_A_PARK = frozenset((WorkflowLabel.VALIDATING, WorkflowLabel.IN_REVIEW))

# The road a requirements-drift resume comes down.
_ROAD = _disposition.FixRoad(
    _guards._ROUTE_DEV_DRIFT_RESUME,
    left="resume left committed work on the branch",
    earned_by="an edit to this issue",
    answers_an_edit=True,
)


def _records_an_open_drift(state: PinnedState, outcome: str, route: WorkflowLabel) -> None:
    """Record whether the edit that earned this resume is still unanswered.

    A park is what leaves it unanswered -- a question, a timeout, a tree
    nobody could publish, a push that did not land -- and the reply that
    clears that park is this road's to read: the report the edit is owed is
    the one that reply writes, and read as an ordinary fix instead the commit
    would go out with no report at all and the reviewer behind it would run
    over work nothing describes.

    Only where a park actually STANDS, because a reply is what the claim is
    for. A candidate the size gate held parks nobody: the issue is the
    adjudication's, which publishes that commit itself, so the edit is
    answered by that publication rather than by a reply nobody is waiting for.
    And only on a `route` whose park `validating` answers: a park the rebase
    loop takes is answered by that loop, which reads no such claim.

    Every other outcome answers the edit, and the fresh review budget a
    hand-back recorded goes with it -- but only once the publication that
    budget was reset for has actually happened, since that publication is the
    whole of what the record is about. An `ACK:` while a commit is still
    withheld for the report it owes answers the edit in words and publishes
    nothing, so the reply that finally publishes would spend a round the edit
    had already bought back. Left standing past a publication instead, it
    would spend nothing for an edit nobody is answering any more.
    """
    if outcome == _state._OUTCOME_PARKED and state.get(_pinned_keys.AWAITING_HUMAN):
        if route in _CONTINUED_PAST_A_PARK:
            state.set(_state._OPEN_DRIFT, True)
        return
    answered = [_state._OPEN_DRIFT]
    if not _drift_reports._owes_an_unrecorded_report(state):
        answered.append(_report_delivery.OWED_ROUND_RESET)
    for claim in answered:
        if state.get(claim):
            state.set(claim, None)


def _post_user_content_change_result(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    run: _models._DevFixRun,
) -> str:
    """Post-resume handling for a user-content-change dev resume.

    Returns one of:

    * ``"ack"`` -- the dev produced no commit but explicitly signaled
      acknowledgement via the `ACK: ...` marker emitted by
      `_build_user_content_change_prompt`. The reply is posted on the
      issue as an FYI and the handler does NOT park `awaiting_human`.
      Caller decides what to do with the label: validating stays put
      (the reviewer reruns on the current head); in_review bounces
      back to `validating` (the prior reviewer approval was for the
      old requirements, so the in_review HITL ready-ping must wait
      for a re-approval) WITHOUT spawning `documenting` -- no commit
      landed for the docs pass to react to.
    * ``"pushed"`` -- new commit landed and the push succeeded, OR this
      no-commit run found a committed-but-unpublished fix stranded on the
      branch by a prior parked / interrupted resume and published it (the
      stranded-fix gate every fix road shares).
      Validating stays on `validating` (and bumps `review_round`) so
      the reviewer re-evaluates the new head; in_review also hands
      straight back to `validating`. Docs are not run on this exit --
      the single docs pass is deferred to the final-docs handoff after
      reviewer approval. Any stale approval state must be reset by
      the caller before relabeling.
    * ``"reported"`` -- only where the caller named what the resume was
      `handed`: the dev produced no commit and ended on a report outcome,
      which is recorded for the head the pull request already carries.
      Routed like an ack -- the same head, re-reviewed against the new
      requirements -- with the reviewer held until the report is confirmed.
    * ``"parked"`` -- timeout, dirty tree, push fail, silent crash
      (empty `last_message`), OR a no-commit response WITHOUT the
      `ACK:` marker (treated as a clarification question via
      `_on_question`). State already carries the park flags. A
      shutdown-killed (interrupted) run also returns ``"parked"`` but
      WITHOUT setting any park flags or posting -- the run is ignored
      and the next tick retries the resume.

    The explicit `ACK:` marker is required because a generic non-empty
    no-commit response is often a clarification question, not an
    acknowledgement; swallowing it as an ack would post a misleading
    "existing work satisfies" comment AND continue the workflow with
    `awaiting_human=False`, stranding the real question.

    A caller naming `handed` also holds the run to the report contract: the
    report of a commit this run made is recorded before the gate -- a run
    that committed with none parks instead -- and a stranded commit the issue
    already owes a report for is not published without one. The caller binds
    what was recorded, on ``"pushed"`` and ``"reported"``, once its own
    bookkeeping is written.

    Whether the edit is still unanswered is recorded for that same caller
    (`_records_an_open_drift`), which is the one that reads it back: a route
    holding the reply to no report contract has nothing to continue on the
    far side of a park, and a claim written for it would be one nothing ever
    answers. An interrupted run is the one outcome that records nothing
    either way: nothing it staged is written, so the next tick re-detects the
    same edit and resumes again rather than continuing a park nobody took.
    """
    if _guards._ignore_if_interrupted(issue, run.agent_result):
        return _state._OUTCOME_PARKED
    outcome = _ROAD.disposes(gh, spec, issue, state, run)
    if run.handed is not None:
        _records_an_open_drift(state, outcome, run.handed.route)
    return outcome
