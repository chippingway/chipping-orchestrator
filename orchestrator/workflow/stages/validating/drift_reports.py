# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a requirements-drift resume's report hangs on, read for the disposition that records it first.

Of the runs handed the report contract, one taken to have committed with no report never reaches the push
(`fix_disposition.FixRoad`), and one over a commit stranded on the branch publishes it only under a report
(`_withholds_the_stranded`). A run handed none is held to neither.

The stations of that report, and what an edit's resume leads to, are in
`docs/state-machine.md#user-content-drift-detection`.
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
    """The run read as its own capture names it, its checkout proved ahead of the handoff; None where the tick is held.

    A run with no pending capture of its own is handed back as it came.
    Otherwise what the disposition is decided on is settled before that capture
    is handed on, and rides the run: the head the capture names as the one the
    run left, where the branch stands against its publication where no caller
    names the head the push replaces, and the checkout's status, read last: again
    behind such a proof, since the tree is writable while one is taken.

    None keeps the capture and holds the tick with nothing written: a status
    that established nothing, or, for a run whose head reads as unmoved, any proof
    that did not return.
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
    """Whether a commit stranded on the branch before this run stays unpublished, and owed.

    A run handed no report contract withholds nothing. Under one, a reply that brings no report withholds the
    commit, and the debt goes down with the refusal: withheld with none, the commit would sit in the checkout
    with nothing saying the pull request is short of it. A run taken to have COMMITTED owes a report of its own
    ahead of the gate instead.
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

    Committed work nobody described is the first reading, whatever record an
    EARLIER run left: that record is an account of the branch before those
    commits.

    The debt an undeliverable-report park leaves with nothing recorded at all
    is the other: a flag, or the park's own reason, and no record to publish
    from. Records are asked as CLAIMS, so one nobody can read is still a
    record -- parked by the owner that reads it -- and not this.

    The undescribed-work flag answers for itself, ahead of the debt it can
    be written beside.
    """
    if state.get(_report_delivery.UNREPORTED_WORK):
        return True
    if not _report_delivery.owes_a_report(state):
        return False
    return not (
        _delivery_state.carries_delivered_report(state)
        or _record_state.carries_pending_report(state)
    )
