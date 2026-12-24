# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The completion report a reviewer-requested fix hands back, recorded first.

An automated reviewer that requests changes resumes the developer under the
`fixing` label, and what that session hands back is a report as well as,
perhaps, a commit. The reviewer behind the next round is handed the report as
its account of what this round did, and the session is gone the moment the tick
moves on -- so it is recorded on the pinned comment ahead of the size gate and
the push, exactly as an initial implementation's and a drift resume's are.

What this road publishes is work a report on the pull request describes, or it
publishes nothing. A run that committed and wrote no report parks for the reply
that resumes the session to write one, and that holds whether or not the run
finished: the engine exempts an incomplete run from the contract because the
roads it serves publish nothing either way, while this road publishes, so a
nonzero exit, a provider refusal and a launch nothing invoked are each parked
here as the missing report they also are.

A run that committed NOTHING and wrote a report is the one publication with no
code in it. The fix prompt asks for exactly that where a reviewer's item names
report content and no repository change -- a missing explanation, rationale, or
risk -- so reading such a reply as the question it is not would park an issue
whose developer finished.

What that road publishes onto is the head the pull request already carries, and
that head has to be PROVED rather than assumed. "This run committed nothing" is
what the disposition beside it answers, and it answers the same way for a
checkout nobody could read, a fetch that failed, a divergence git refused and a
remote that moved -- every one of which may be a branch carrying a commit the
pull request has not got. So this road asks for the affirmative reading instead:
a clean tree, a local HEAD that reads, a remote tip that reads, the two equal,
and the code-publication receipt naming that same commit on the pull request the
report will go onto. Short of all of it the round parks rather than reporting,
because a report published over work nobody has seen describes a head no
reviewer will ever read -- and the commit under it reaches the pull request the
way every other does, through the gate, once the reading that refused can be
taken.

A commit an EARLIER run left unpublished is a different question asked of a
different run. The report of it was that run's to record, so this road
publishes it through the ordinary gate whether or not the reply describes it --
withheld instead, it would sit in the checkout with the one tick that could
have sent it spent on a park -- and the debt the run that made it left is what
holds the reviewer off the head it lands on. A reply that IS a report is
recorded and bound to that publication, since a report written over the branch
as it stands describes that commit too.

Nothing is bound here, and on the road with no code in it nothing is SPENT here
either. What happens to the report once it is recorded -- bound to the
publication and settled, `report_settlement`'s, asked by the caller behind the
relabel, or held in front of the reviewer until it is, `report_hold`'s -- is
also where the round and the bookmarks that handover closes are written, from
the pair frozen onto the record: a report nothing confirmed has bought no
handover, so nothing of one may be durable before it lands. A pushed fix is the
other way round -- its round was spent by a commit that reached the pull
request, in the write the size gate made beside its own receipt.

A report the run's launch captured as it returned (`fix_road`) is recorded by
handing that capture to the delivery (`implementing/captured_report`), the
change request the run answered retired and what the tick settled around the
run riding that very commit, so the report has one owner at a time; a report
alone that parks over loose work or a head the branch or the receipt refused is
recorded nowhere, so its capture is withdrawn first, and the reply that answers
the park is captured afresh; one over a reading that did not return -- a
status, a fetch, a count -- keeps the capture and holds the tick with nothing
written, so the recovery reads it again and publishes the report it holds
with no developer run.

Every park this road takes carries the input the run's prompt delivered into
its own write. A park durable over feedback that still reads as unanswered is
one the next tick reads as fresh, resuming the developer again over the very
comments this round answered, with no human having said anything.

The disposition itself is the one every fix road shares (`fix_disposition`):
this owner declares the road a reviewer-requested round comes down (`_ROAD`) --
its route, the input settled ahead of each park, the published head a report
alone is proved on (`fix_report_evidence`), the parks taken through the guarded
commit that retires the request, and the words of its unfinished-work park.
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import guards as _guards
from orchestrator.workflow.stages.validating import fix_disposition as _disposition, models as _models

# The road a reviewer-requested round comes down.
_ROAD = _disposition.FixRoad(
    _guards._ROUTE_DEV_FIX,
    left="left committed work on the branch answering the reviewer's requested changes",
    earned_by="a review round",
    answers_a_request=True,
)


def _post_requested_fix_result(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    run: _models._DevFixRun,
) -> str:
    """Post-agent handling for a fix round that owes its report.

    Returns one of:

    * ``"pushed"`` -- a new commit, or one an earlier run stranded under a
      report that describes it, passed the size gate and reached the pull
      request. The caller closes its round and bookmarks, hands the issue back
      to `validating`, and binds the report to that publication.
    * ``"reported"`` -- the run committed nothing and ended on a report
      outcome, which is recorded for the head the pull request already
      carries. Routed exactly as a pushed fix is -- back to `validating` for a
      fresh round over the report and requirements being handed on -- with the
      reviewer held until the report is confirmed.
    * ``"parked"`` -- a timeout, a dirty tree, a push that did not land, a
      question, a report this build cannot record, or a run that committed and
      reported nothing. State already carries the park flags. A
      shutdown-killed (interrupted) run also returns ``"parked"`` but WITHOUT
      setting any park flags, posting, or publishing, so the next tick re-runs
      the round from durable state.

    The caller names what its resume was `handed`, which is what holds the run
    to the report contract: the report of a commit this run made is recorded
    before the gate, and a run that committed with none parks instead. A commit
    an EARLIER run stranded is not held to this run's contract -- its own
    report was that run's to record -- so it reaches the gate either way, and
    the debt that run left is what holds the reviewer off the head it lands on.
    """
    return _ROAD.disposes(gh, spec, issue, state, run)
