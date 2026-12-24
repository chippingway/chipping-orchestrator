# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a requirements-drift resume's report hangs on, read for the disposition that records it first.

An edit landing once a pull request is open resumes the developer instead of
re-deciding the work, and what that session hands back is a report as well as,
perhaps, a commit. The report is the reviewer's only account of what the
resumed session did, and the session is gone the moment the tick moves on -- so
it is recorded on the pinned comment ahead of the size gate and the push, as an
initial implementation's is, and stamped with the requirements revision its
CALLER handed it rather than with whatever the issue says by the time
publication succeeds. On both review stages, and on the body edit
`resolving_conflict` resumes over the pull request it is rebasing, that is the
revision the resume's own prompt-delivery record fingerprints -- the read the
prompt was built from, which is also the baseline its settlement writes, so no
reader is left holding a report against requirements its own prompt already
contained. The recording, and the park a run that committed and did not finish
is held under, are the one recorder every fix road shares
(`fix_disposition.FixRoad.records`); this owner holds what the drift road's
disposition reads around it.

What this road publishes is work a report on the pull request describes, or it
publishes nothing. A run that committed and wrote no report parks for the reply
that resumes the session to write one, and the work it left is recorded as
undescribed beside the debt (`_owes_the_undescribed`).

A commit an EARLIER run left stranded is the same question asked of a different
run: it is published by this road or not at all, and only under a report that
describes it. So a reply that brings none withholds it and records the debt
(`_withholds_the_stranded`), whichever run left it and whatever became of that
run, while the reply keeps its own road -- an `ACK:` is still an answer to the
edit, a question is still a question -- and the review hold behind them asks a
human for the report the work is missing. A reply that IS a report publishes
it, since a report written over the branch as it stands describes that commit
too.

A run that committed nothing and wrote a report is the one publication with no
code in it -- the drift prompt asks for a report whenever the report has to
change -- and it goes onto the head the pull request already carries, needing
no new commit, once the tree is proved to carry nothing that head does not.

A drift resume launched on its road leaves its report captured as it returns
(`implementing/drift_road`), so the recording is that capture's transfer into
the delivery (`implementing/captured_report`), minted from what the capture
kept and handed off in the very commit that records it, and recorded from the
run as ever where no capture of it stands. A park that hands the report to
nobody -- the loose tree beside a report with no commit -- withdraws the
capture first, so the reply answering it is captured afresh. The status of the
checkout a captured run's commit goes out from is read ahead of that transfer
(`_proved_ahead_of_the_handoff`), so a status that establishes nothing keeps
the capture for a reading that returns rather than parking past a report
already handed off.

Nothing is bound here. What happens to the report once it is recorded -- bound
to the publication and settled, `report_settlement`'s, asked by the caller once
its own bookkeeping is written, or held in front of the reviewer until it is,
`report_hold`'s -- follows the relabel on `in_review`, so no settled report ever
stands beside a label still claiming the approval it made stale.
"""
from __future__ import annotations

from dataclasses import replace

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.config import models as _config_models
from orchestrator.git.verification import status as _worktree_status
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    report_delivery as _report_delivery,
    report_delivery_state as _delivery_state,
    report_outcome_models as _outcome_models,
    report_outcomes as _outcomes,
    report_record_state as _record_state,
)
from orchestrator.workflow.stages.implementing import captured_report as _captured_report
from orchestrator.workflow.stages.validating import models as _models, stranded as _stranded

_REPORTS = (_outcome_models._ReadyReport, _outcome_models._VerifiedReport)


def _reports(agent_result: AgentResult) -> bool:
    """Whether a run closed on one of the two report outcomes."""
    return isinstance(_outcomes._report_outcome_of_run(agent_result), _REPORTS)


def _owes_the_undescribed(state: PinnedState) -> None:
    """Record that this road is holding commits no report describes.

    Both flags, because they answer different readers. The debt is what the
    review hold and the resume that reads a reply as the report it asked for
    ask; the undescribed-work flag is what says these particular commits are
    the ones nothing accounts for, so a record an EARLIER run left cannot be
    mistaken for their description.
    """
    state.set(_report_delivery.UNREPORTED_WORK, True)
    state.set(_report_delivery.OWED_REPORT, True)


def _proved_ahead_of_the_handoff(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    run: _models._DevFixRun,
) -> _models._DevFixRun | None:
    """The run read as its own capture names it, its checkout proved ahead of the handoff; None where that holds.

    The report is recorded ahead of the gate and the push, and a run whose
    own capture stands pending records it by handing that capture on -- the
    baseline and what its road settles riding the same commit. Every reading
    the disposition is decided on is therefore taken before that handoff, and
    taken once. The head the run left is the one its capture names, read as
    it returned, never a second reading a HEAD that will not read would
    answer as no commit.

    Where no caller names the head the push replaces, where the branch stands
    against its publication is proved next -- for a commit the run made,
    whose lease it is, and for a run that committed nothing over a branch an
    earlier run may have left unpushed alike -- and handed to the publication
    rather than proved again behind the handoff. A status that established
    nothing during that proof keeps the capture and holds the tick, nothing
    written, for the next dispatch to read again
    (`parks_beside_the_capture`): nothing may be pushed out of that checkout,
    and a park taken after the handoff would strand the report it describes.
    For a run that committed nothing, any proof that did not return holds the
    same way, since it is no evidence there is nothing to publish. A commit
    the run made is the evidence in hand, so a fetch or a count that did not
    return, or a checkout that moved under it, leaves it leased to the head
    the run began on, as `dev_fix._publishable_dev_fix` leases any other.

    The status of the checkout is read last, so the one the publication
    proves the tree on is the latest reading taken ahead of the handoff, and
    one that establishes nothing holds the tick the same way. What the
    readings found rides the run, for the publication to decide on rather
    than reading any of it again. A run with no capture of its own is
    recorded and proved as ever.
    """
    source = _captured_report.pending_source(state, run.agent_result)
    if not source:
        return run
    captured = replace(run, after_sha=run.after_sha or source)
    evidence = None
    if not captured.published_head:
        evidence = _stranded._stranded_evidence(spec, captured.worktree, state, issue)
        committed = captured.after_sha != captured.before_sha
        if evidence.unread_tree or (evidence.unread and not committed):
            _captured_report.parks_beside_the_capture(gh, issue, state, run.agent_result, unread=True)
            return None
    tree = _worktree_status._worktree_status(run.worktree)
    if not (tree.readable or tree.paths):
        _captured_report.parks_beside_the_capture(gh, issue, state, run.agent_result, unread=True)
        return None
    return replace(captured, tree=tree, evidence=evidence)


def _withholds_the_stranded(state: PinnedState, run: _models._DevFixRun) -> bool:
    """Whether a commit an earlier run stranded stays unpublished, and owed.

    This road is the only one that publishes such a commit, and it may only
    publish it under a report that describes it -- so a reply that brings
    none withholds it, whatever became of the run that left it. Which run
    that was decides nothing: what the pull request would come to carry is a
    commit nothing on it describes either way.

    The debt goes down with the refusal rather than a park, because the reply
    that earned it keeps its own road -- an `ACK:` is still an answer to the
    edit, a question is still a question -- and it is the review hold behind
    them that asks a human for the report the work is missing. Withheld with
    no debt, the commit would sit in the checkout with nothing saying the
    pull request is short of it.

    A reply that IS a report publishes it, since a report written over the
    branch as it stands describes that commit as well as anything this run
    added.

    A run that COMMITTED is not this question, whatever the branch carries
    under it. It owes a report of its own before anything it made may be
    published, and the recording ahead of the gate is what holds it to that
    -- so a reply with none parks there, asking the human for the report both
    commits are short of, rather than being posted as an acknowledgement of
    an edit this run answered in code.
    """
    stranded = run.published_head and run.after_sha == run.before_sha
    if run.handed is None or not stranded:
        return False
    if _reports(run.agent_result):
        return False
    _owes_the_undescribed(state)
    return True


def _owes_an_unrecorded_report(state: PinnedState) -> bool:
    """Whether the issue owes a report no record of this issue's describes.

    Committed work nobody described -- a completed run's, or a commit the
    handed-request recovery's branch reading found the pull request has not
    got, which a launch that may have run may have left -- is the first
    reading, and it is
    the only one that survives a record left by an EARLIER run: that
    record is an account of the branch before those commits, so publishing
    them under it would settle a report of work it never saw and send the
    reviewer the whole branch under it. It is retired by a report written over
    the branch as it stands, which is what the reply to its park brings.

    The debt an undeliverable-report park leaves with nothing recorded at all
    is the other: a flag, or the park's own reason, and no record to publish
    from. Records are asked as CLAIMS, so one nobody can read is still a
    record -- parked by the owner that reads it -- and not this.

    The undescribed-work flag answers for itself, ahead of the debt it is
    normally written beside. Only a report written over the branch as it
    stands retires it, and that report retires the debt in the same write --
    so a flag standing without one says an owner cleared the debt over a
    report about some earlier head, and the commits it never saw are
    undescribed whatever the comment says is owed.
    """
    if state.get(_report_delivery.UNREPORTED_WORK):
        return True
    if not _report_delivery.owes_a_report(state):
        return False
    return not (
        _delivery_state.carries_delivered_report(state)
        or _record_state.carries_pending_report(state)
    )
