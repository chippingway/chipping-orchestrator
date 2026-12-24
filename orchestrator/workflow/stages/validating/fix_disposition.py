# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one disposition every finished developer fix reaches, read against the road it came down.

Three roads hand this stage a finished developer fix: the plain one
(`_handle_dev_fix_result`) -- a reply to a park, and the `fixing` stage's
resume of a round whose report, where it wrote one, is already recorded -- the
requirements-drift resume (`drift_outcomes`), and the reviewer-requested round
(`fix_reports`). The
questions after the run are the same on all three and asked in one order
(`FixRoad.disposes`): an interrupted run first, so a shutdown-killed agent
parks nothing and the next tick simply retries it; then the timeout, parked as
the session limit where an account quota is what stopped the run, since the
timeout park would drop the quota, its reset, and the diagnostics the operator
waits it out on; then whether the run left anything to publish; a run that
left nothing read as the silent reply it is; and last the report recorded and
the fix published, in that order.

What differs between the roads is the small frozen record each declares
(`FixRoad`): the route its own parks name, whether the run answers an edit or a
reviewer's request, and the clauses of the park a run that committed and did
not finish is held under. An edit's resume is proved ahead of its report's
handoff, withholds a commit an earlier run stranded until a report describes
it, and reads an `ACK:` as the answer the drift prompt invites. A reviewer's
request records the input its prompt delivered ahead of every park this road
takes, proves the published head affirmatively before a report with no code
in it is recorded, and takes the parks that hold its report through the report
domain's guarded commit, retiring the request in the same write. The plain
road is neither: its run has no report left to record here.

On a road whose caller holds the run to the report contract -- one naming
what the run was `handed` -- the report is recorded on the comment before the
gate reads the candidate (`FixRoad.records`, ahead of
`dev_fix._publish_dev_fix`), because past that line the gate can hold it, the
push can fail, and the process can die -- and the session that wrote it is
already gone. Binding it to the publication the push left is the caller's,
behind its own bookkeeping. What such a road publishes is work a report on the
pull request describes, or nothing: a run that committed and wrote no report
parks for the reply that resumes the session to write one, whether or not the
run finished. The engine exempts an incomplete run from the contract because
the roads it serves publish nothing either way; these publish, so a nonzero
exit, a provider refusal and a launch nothing invoked are each parked here as
the missing report they also are. The `fixing` stage's resume records its
round's report through this same recorder (`stages/fixing/reporting.py`),
under a road of its own.
"""
from __future__ import annotations

from dataclasses import dataclass

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.verification import status as _worktree_status
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    comments as _comments,
    guards as _guards,
    messages as _messages,
    report_commits as _commits,
    report_delivery as _report_delivery,
)
from orchestrator.workflow.stages.implementing import (
    captured_report as _captured_report,
    checkout_parks as _checkout_parks,
    parks as _dev_parks,
    session_read as _session_read,
)
from orchestrator.workflow.stages.validating import (
    dev_fix as _dev_fix,
    drift_reports as _drift_reports,
    fix_report_evidence as _evidence,
    models as _models,
    state as _state,
)

# The outcome of an edit's resume that answered it in words: `ACK:` and a
# reason, with nothing to publish.
_ACK = "ack"

# Why a run that committed and did not finish leaves its commit where it is.
# The engine's own notice speaks for a developer that finished and declined to
# report, and would tell this human their session wrote something it never did.
# `left` and `earned_by` are the road's own words for what the run answered.
_UNFINISHED_PARK = (
    "{mentions} this issue's developer {left} and did not finish -- a nonzero "
    "exit, a provider refusal, or a launch nothing invoked -- so no "
    "completion report of that work exists. Nothing was published: whatever "
    "this run committed is still in the worktree, the branch is untouched, "
    "and the pull request still stands on the commit it already carried. Work "
    "{earned_by} earns reaches the pull request with the report of it or not "
    "at all, because a reviewer handed a commit nobody described has no "
    "account of what was done and no session left to ask. Reply and the "
    "orchestrator resumes the session; the report it writes then is the one "
    "that gets published, and it publishes this commit with it."
)


@dataclass(frozen=True)
class FixRoad:
    """What one road a finished developer fix comes down differs in, and the disposition every road shares."""

    # The route this record's own parks name: the question park and a report
    # alone's loose-tree park. No other park reads it: the timeout and
    # failed-push parks name no route, the publication's tree check names
    # `_guards._ROUTE_DEV_FIX` itself (`dev_fix._publish_dev_fix`), and the
    # size gate owns its own park reasons.
    route: str
    # The road's clauses of `_UNFINISHED_PARK`: what the run left, and what
    # earns work its publication. Unread on a road that records no report.
    left: str = ""
    earned_by: str = ""
    # A requirements-drift resume. Its run is proved ahead of its report's
    # handoff (`drift_reports._proved_ahead_of_the_handoff`), a commit an
    # earlier run stranded is withheld until a report describes it
    # (`drift_reports._withholds_the_stranded`), an `ACK:` reply answers the
    # edit, and a report alone stakes a tree proved clean.
    answers_an_edit: bool = False
    # A reviewer-requested round. What its prompt delivered is recorded ahead
    # of every park this road takes, a report alone stakes the head the
    # pull request carries proved affirmatively, and the parks that hold its
    # report go through the guarded commit decided on the handed road,
    # retiring what that road retires -- the caller's own guarded commit lands
    # a session-limit park.
    answers_a_request: bool = False

    def disposes(
        self, gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
        run: _models._DevFixRun,
    ) -> str:
        """Read what a finished fix left, in the order every road shares.

        `pushed`, `reported`, `ack` (an edit's resume only), or `parked`. An
        interrupted run is `parked` with nothing posted, published, or staged
        to write, so the next tick retries it.
        """
        if _guards._ignore_if_interrupted(issue, run.agent_result):
            return _state._OUTCOME_PARKED
        if run.agent_result.timed_out:
            self._settles(state, run)
            if _session_read._is_session_limit(run.agent_result):
                self._parks_the_question(gh, issue, state, run)
            else:
                _dev_fix._park_dev_fix_timeout(gh, issue, state, run.before_sha)
            return _state._OUTCOME_PARKED
        proved = run
        if self.answers_an_edit:
            proved = _drift_reports._proved_ahead_of_the_handoff(gh, spec, issue, state, run)
        if proved is None:
            return _state._OUTCOME_PARKED
        publishable = _dev_fix._publishable_dev_fix(spec, issue, state, proved)
        if publishable is None or (
            self.answers_an_edit and _drift_reports._withholds_the_stranded(state, publishable)
        ):
            return self._reads_the_silent_reply(gh, spec, issue, state, proved)
        return self._publishes(gh, spec, issue, state, publishable)

    def records(self, gh: GitHubClient, issue: Issue, state: PinnedState, run: _models._DevFixRun) -> bool:
        """Record the report the run wrote, ahead of the gate; True where nothing may be published.

        A report the run wrote is recorded -- by handing on the run's own
        capture where one stands pending (`implementing/captured_report`) --
        and the gate reads the candidate behind it; a report this build cannot
        record parks, as it does on every road. A run that wrote NO usable
        report records the debt and the work no report describes
        (`drift_reports._owes_the_undescribed`), and is parked as the missing
        report it is, under this road's clauses.

        A run an account quota stopped records the same debt but takes the
        session limit the shared question park takes, as a question would:
        the quota and its reset are what the operator waits out, and the
        missing-report park would refuse the bare continue that retries it.
        """
        if _captured_report.recording_stops_the_tick(gh, issue, state, run.agent_result, run.handed):
            return True
        if _drift_reports._reports(run.agent_result):
            return False
        _drift_reports._owes_the_undescribed(state)
        if _session_read._is_session_limit(run.agent_result):
            self._parks_the_question(gh, issue, state, run)
            if not self.answers_a_request:
                gh.write_pinned_state(issue, state)
            return True
        notice = _UNFINISHED_PARK.format(mentions=config.HITL_MENTIONS, left=self.left, earned_by=self.earned_by)
        if self.answers_a_request:
            state.state_data.update(run.handed.retires)
            _report_delivery.parks_the_debt(
                _commits.ReportCommit(gh, issue, state), state, notice, run.handed.watermarks,
                parking=_report_delivery.PARKING.behind(run.handed),
            )
        else:
            _report_delivery.parks_an_undeliverable_report(gh, issue, state, notice)
        return True

    def _reads_the_silent_reply(
        self, gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
        run: _models._DevFixRun,
    ) -> str:
        """Read a run that left nothing to publish: a report, an `ACK:`, or a question.

        A report comes first where the road holds the run to the report
        contract, because the prompt asks for one whenever the report has to
        change and no repository change is due -- and a report needs no commit
        to be delivered, so reading it as the question it is not would park an
        issue whose developer finished. An `ACK:` is an answer only to an
        edit, whose prompt invites it, and is required rather than inferred: a
        generic non-empty reply with no commit is far more often a clarifying
        question. Everything else is the question it has always been read as.
        """
        if run.handed is not None and _drift_reports._reports(run.agent_result):
            return self._records_a_report_alone(gh, spec, issue, state, run)
        acknowledged = self.answers_an_edit and _messages._drift_ack_reason(run.agent_result.last_message or "")
        if acknowledged:
            _post_drift_ack(gh, issue, state, acknowledged)
            return _ACK
        self._settles(state, run)
        self._parks_the_question(gh, issue, state, run)
        return _state._OUTCOME_PARKED

    def _records_a_report_alone(
        self, gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
        run: _models._DevFixRun,
    ) -> str:
        """Record the report of a run that committed nothing, and say how.

        `reported` once it is recorded, whether or not it settles later: the
        reviewer is held until it does, so the caller routes the head exactly
        as it routes a landed fix -- or, for an edit, an `ACK:`.

        The head the report goes onto is proved first, because this road
        publishes onto one it does not push: a tree proved clean for an edit,
        and for a reviewer's request the head the pull request carries proved
        affirmatively (`fix_report_evidence._proves_the_published_head`).
        Either refusal parks with the report recorded nowhere, so the run's
        own capture of it is withdrawn first and the reply that answers the
        park is captured afresh; a reading that did not return keeps that
        capture instead, the tick held for the recovery to read it again.

        Over loose work the debt outlives the tree park, which names the
        files rather than the report: this run DID report, and the reply that
        answers the park is read as the answer to the report it asked for. An
        unproved head behind a clean tree is the request's own park
        (`fix_report_evidence._parks_the_unproved_head`).
        """
        tree = run.tree or _worktree_status._worktree_status(run.worktree)
        if self.answers_a_request:
            proved = _evidence._proves_the_published_head(spec, issue, state, run.worktree, tree)
        else:
            proved = tree.is_clean if (tree.readable or tree.paths) else None
        if not proved and not _captured_report.parks_beside_the_capture(
            gh, issue, state, run.agent_result, unread=proved is None,
        ):
            return _state._OUTCOME_PARKED
        if not tree.is_clean:
            state.set(_report_delivery.OWED_REPORT, True)
            self._settles(state, run)
            _checkout_parks._on_unpublishable_tree(
                gh, issue, state, _guards._ParkedRun(run.agent_result, self.route), tree,
            )
            return _state._OUTCOME_PARKED
        if not proved:
            return _evidence._parks_the_unproved_head(gh, issue, state, run)
        if self.records(gh, issue, state, run):
            return _state._OUTCOME_PARKED
        state.set("silent_park_count", 0)
        return _state._OUTCOME_REPORTED

    def _publishes(
        self, gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
        run: _models._DevFixRun,
    ) -> str:
        """Push what the run left through the gate, the report of a run that owes one recorded first."""
        self._settles(state, run)
        if _owes_a_report_of_its_own(run) and self.records(gh, issue, state, run):
            return _state._OUTCOME_PARKED
        if not _dev_fix._publish_dev_fix(gh, spec, issue, state, run):
            return _state._OUTCOME_PARKED
        return _state._OUTCOME_PUSHED

    def _parks_the_question(self, gh: GitHubClient, issue: Issue, state: PinnedState, run: _models._DevFixRun) -> None:
        """Park the run as the question, or the session limit, the shared developer park reads it as."""
        _dev_parks._on_question(gh, issue, state, _guards._ParkedRun(
            run.agent_result, self.route, before_sha=run.before_sha,
        ))

    def _settles(self, state: PinnedState, run: _models._DevFixRun) -> None:
        """Record a request's delivered input ahead of the park or the publication behind this call.

        Taken first because some of what follows writes the comment before the
        caller does: the parks that hold a report go through the report
        domain's guarded commit, and the size gate writes its own records and
        owns its own park reasons. A process dying between such a write and the
        caller's would leave an issue parked over feedback that still reads as
        unread -- which the next tick resumes the developer over again. The
        timeout, question, loose-tree, and failed-push parks only stage the
        park in memory; on this road the caller's guarded write
        (`requested_changes._answers`) lands them, with the input this records.
        """
        if self.answers_a_request:
            _evidence._consumes_the_delivered(state, run)


def _owes_a_report_of_its_own(run: _models._DevFixRun) -> bool:
    """Whether the report contract is THIS run's to answer before the gate.

    A run handed no report contract owes none. One that COMMITTED owes the
    report of what it committed, whatever else
    the branch was already carrying. A run that committed nothing is
    publishing a commit an EARLIER run left unpublished, whose report was
    that run's to record: it owes one only where it wrote one, since a report
    written over the branch as it stands describes the commit it sends. An
    edit's resume never reaches the gate with a stranded commit and no report
    -- it withholds that commit instead -- while a reviewer's round publishes
    it, and the debt the earlier run left holds the reviewer off the head.
    """
    if run.handed is None:
        return False
    if run.after_sha != run.before_sha:
        return True
    return _drift_reports._reports(run.agent_result)


def _post_drift_ack(gh: GitHubClient, issue: Issue, state: PinnedState, reason: str) -> None:
    quoted = _messages._as_blockquote(reason)
    _comments._post_issue_comment(
        gh, issue, state,
        ":speech_balloon: dev session reports the existing work "
        f"satisfies the edit:\n\n{quoted}",
    )
    state.set("silent_park_count", 0)


# The plain road: a reply to a park, and a fixing round with no report left to record.
_PLAIN = FixRoad(_guards._ROUTE_DEV_FIX)


def _handle_dev_fix_result(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState, run: _models._DevFixRun,
) -> bool:
    """Post-agent handling for a dev fix with no report left to record, on the plain road.

    Returns True if a fix was committed, pushed, and the caller should
    advance the label (validating routes the issue back to `validating`
    on True so the reviewer re-runs against the new head; any stale
    approval state must be reset by the caller before relabeling). A
    no-new-commit run also returns True when it published a stranded fix
    a prior parked run had committed (see `stranded._stranded_evidence`).
    Returns False if the run produced no fix (timeout, no-new-commit, dirty
    tree, or push failure); caller should write state and return.
    A shutdown-killed (interrupted) run also returns False WITHOUT parking,
    posting, or publishing, so the next tick re-runs the dev cleanly.

    `run.after_sha`, when provided, is the post-agent HEAD the caller already
    read (e.g. the fixing handler's ACK fast path); passing it avoids a
    redundant `_head_sha` call. When None it is read here.
    """
    return _PLAIN.disposes(gh, spec, issue, state, run) == _state._OUTCOME_PUSHED
