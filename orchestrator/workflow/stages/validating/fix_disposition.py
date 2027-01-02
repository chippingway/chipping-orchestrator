# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one disposition finished developer fixes share, read against the road each came down.

Three roads bring a finished developer fix here: the plain one (`_handle_dev_fix_result`), the requirements-drift
resume (`drift_outcomes`), and the reviewer-requested round (`fix_reports`). The questions after the run are asked in
one order (`FixRoad.disposes`): an interrupted run first; then the timeout, parked as the session limit where an
account quota is what stopped the run (`parks._park_session_limit`); then whether there is anything to publish; a run
with nothing to publish read for a report or an `ACK:` its road takes, and otherwise handed to the shared park that
classifies it (`parks._on_question`); and last the report a run owes recorded and the fix published, in that order.

What differs between the roads is the small frozen record each declares
(`FixRoad`).

A run that owes a report of its own (`_owes_a_report_of_its_own`) publishes only behind the record of it on the
comment (`FixRoad.records`, ahead of `dev_fix._publish_dev_fix`), because past that line the gate can hold the
candidate, the push can fail, and the process can die -- and the run that wrote it has already ended. The stations of
that report are in `docs/workflow.md#developer-report-contract-in-developer-prompts` ("The developer report
lifecycle").
"""
from __future__ import annotations

from dataclasses import dataclass

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.verification import status as _worktree_status
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.dev_session import (
    captured_report as _captured_report,
    checkout_parks as _checkout_parks,
    parks as _dev_parks,
    session_read as _session_read,
)
from orchestrator.workflow.engine import (
    guards as _guards,
    messages as _messages,
    report_commits as _commits,
    report_delivery as _report_delivery,
)
from orchestrator.workflow.stages.implementing import drift_disposition as _dev_drift_disposition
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
    # alone's loose-tree park.
    route: str
    # The road's clauses of `_UNFINISHED_PARK`: what the run left, and what
    # earns work its publication. Unread on a road that records no report.
    left: str = ""
    earned_by: str = ""
    # A requirements-drift resume. Its run is proved ahead of its report's
    # handoff (`drift_reports._proved_ahead_of_the_handoff`), a commit
    # stranded before it is withheld until a report describes it
    # (`drift_reports._withholds_the_stranded`), an `ACK:` reply answers the
    # edit, and a report alone stakes a tree proved clean.
    answers_an_edit: bool = False
    # A reviewer-requested round. What its prompt delivered is recorded no
    # later than any park this road takes, a report alone stakes the head the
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
        to write, so a later tick may retry it.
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
        capture where one stands pending (`dev_session/captured_report`) --
        and the gate reads the candidate behind it. A run that finished with no report this
        build can record parks as it does on every road, and a recording that does not
        settle holds the tick. A run that did not FINISH, which that recorder exempts,
        records the debt and the work no report describes
        (`drift_reports._owes_the_undescribed`), and is parked as the missing
        report it is, under this road's clauses.

        A run an account quota stopped records the same debt but parks as the
        session limit, which a bare continue retries.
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
        """Route a run that pushes nothing: to its report, its `ACK:`, or the park `parks._on_question` classifies.

        A report comes first where the road holds the run to the report contract, since it needs no commit to be
        delivered. An `ACK:` is an answer only to an edit, whose prompt invites it, and is required rather than
        inferred: a generic non-empty reply with no commit can be a clarifying question, which taken for an answer
        would leave nobody waiting on it.
        """
        if run.handed is not None and _drift_reports._reports(run.agent_result):
            return self._records_a_report_alone(gh, spec, issue, state, run)
        acknowledged = self.answers_an_edit and _messages._drift_ack_reason(run.agent_result.last_message or "")
        if acknowledged:
            _dev_drift_disposition._post_drift_ack(gh, issue, state, acknowledged)
            return _ACK
        self._settles(state, run)
        self._parks_the_question(gh, issue, state, run)
        return _state._OUTCOME_PARKED

    def _records_a_report_alone(
        self, gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
        run: _models._DevFixRun,
    ) -> str:
        """Record the report of a run that pushes nothing, and say how.

        `reported` once it is recorded, whether or not it settles later.

        The head the report goes onto is proved first (`fix_report_evidence`
        says why): a tree proved clean for an edit, and for a reviewer's request
        the head the pull request carries (`_proves_the_published_head`).
        Either refusal parks with the report recorded nowhere, so the run's
        own capture of it, where one stands, is withdrawn first -- nothing is parked where that is
        refused or never confirmed -- and the reply that answers the park is captured afresh; a
        reading that did not return keeps that capture instead, the tick held for the recovery to
        read it again.

        Over loose work the debt outlives the tree park, which names the
        files rather than the report: this run DID report, and the reply that
        answers the park is read as one that still owes that report.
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
        """Park the run as whatever the shared developer park classifies it as (`parks._on_question`)."""
        _dev_parks._on_question(gh, issue, state, _guards._ParkedRun(
            run.agent_result, self.route, before_sha=run.before_sha,
        ))

    def _settles(self, state: PinnedState, run: _models._DevFixRun) -> None:
        """Record a request's delivered input ahead of the park or the publication behind this call.

        Taken first because some of what follows writes the comment before the
        caller does: the parks that hold a report
        (`report_delivery.parks_the_debt`), and the size gate.
        """
        if self.answers_a_request:
            _evidence._consumes_the_delivered(state, run)


def _owes_a_report_of_its_own(run: _models._DevFixRun) -> bool:
    """Whether the report contract is THIS run's to answer before the gate.

    A run handed no report contract owes none. One whose head reads as another than `before_sha` owes one, whatever
    else the branch was already carrying: it is taken to have committed, though a `before_sha` nobody could read is
    empty and differs from any head. One whose head is still `before_sha` is publishing a commit left on the branch
    before it, whose report was never its own to record: it owes one only where it wrote one.
    """
    if run.handed is None:
        return False
    if run.after_sha != run.before_sha:
        return True
    return _drift_reports._reports(run.agent_result)


# The plain road: a reply to a park, and a fixing round with no report left to record.
_PLAIN = FixRoad(_guards._ROUTE_DEV_FIX)


def _handle_dev_fix_result(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState, run: _models._DevFixRun,
) -> bool:
    """Post-agent handling for a dev fix with no report left to record, on the plain road.

    True only where a fix was pushed: a commit the head comparison (`dev_fix._publishable_dev_fix`)
    attributes to this run, or one stranded on the branch before it. False is a timeout, a run with
    nothing to publish, a dirty tree, or a push that failed, each parked, a candidate the publication
    seam held, or an interrupted run, which is not parked at all.
    """
    return _PLAIN.disposes(gh, spec, issue, state, run) == _state._OUTCOME_PUSHED
