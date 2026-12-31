# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The reviewer, held while this issue still owes its pull request a report.

The hold settles what it can (`report_settlement`), and parks for a human where no retry
can. Anything else still owed holds in silence, and so does a tick whose state the
settlement left withheld. Once nothing is owed, a head this orchestrator rewrote is
asked about last (`report_refresh`). What parks, and why, is under the report hold in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

import logging
from pathlib import Path

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    report_delivery as _report_delivery,
    report_delivery_state as _delivery_state,
    report_evidence as _report_evidence,
    report_record_state as _record_state,
)
from orchestrator.workflow.stages.validating import (
    drift_reports as _drift_reports,
    report_refresh as _report_refresh,
    report_settlement as _settlement,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

_MOVED_REQUIREMENTS = (
    "the issue's requirements have moved since the run that wrote it"
)

_UNRECORDED = (
    "no report of the work it carries is recorded -- the session that "
    "committed it wrote none"
)

_UNSETTLEABLE = (
    "the report it went out as was edited, removed, or written by an author "
    "this deployment does not trust"
)

_LOOSE_CHECKOUT = (
    "the checkout it stands on carries uncommitted work the pull request "
    "does not"
)

_MOVED_CHECKOUT = (
    "the checkout has moved off the commit the report is about"
)


def _report_holds_the_review(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
) -> bool:
    """Hold the reviewer while this issue still owes its pull request a report.

    A report no longer owed leaves the question of a rewritten head, asked
    last because a report this tick settled may be the one that pays it.
    """
    if _report_delivery.owes_a_report(state) and _owed_report_holds(
        gh, spec, issue, state, WorkflowLabel.VALIDATING,
    ):
        return True
    return _report_refresh._rewrite_holds_the_review(gh, spec, issue, state)


def _owed_report_holds(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    label: WorkflowLabel,
) -> bool:
    """Settle the report this issue owes as far as this tick can; True where it is still owed.

    Parked where no retry settles it, held silently where a later tick may,
    and False once nothing is owed. `label` is the stage asking, which the
    settlement is told.
    """
    refusal = _refusal_before_settling(state)
    if refusal:
        _settlement._parks(gh, issue, state, refusal)
        return True
    _settlement._settles_the_report(gh, spec, issue, state, label)
    if not _report_delivery.owes_a_report(state):
        return False
    refusal = _refusal_after_settling(gh, spec, issue, state)
    if refusal:
        _settlement._parks(gh, issue, state, refusal)
        return True
    log.info(
        "issue=#%d still owes its pull request a developer report; holding "
        "until it is confirmed", issue.number,
    )
    return True


def _refusal_before_settling(state: PinnedState) -> str:
    """Why the report still owed can never settle as it stands, or "".

    A debt no record describes, first. Then the requirements the report next
    to be published was written against: the delivery where there is one,
    since binding it replaces any transaction, and the transaction otherwise.
    A record nobody can read answers "" here.
    """
    if _drift_reports._owes_an_unrecorded_report(state):
        return _UNRECORDED
    if _delivery_state.carries_delivered_report(state):
        delivered = _delivery_state.read_delivered_report(state)
        written_against = None if delivered is None else delivered.requirements_revision
    else:
        pending = _record_state.read_pending_report(state)
        written_against = None if pending is None else pending.subject.requirements_revision
    if written_against is None or written_against == state.get(_pinned_keys.USER_CONTENT_HASH):
        return ""
    return _MOVED_REQUIREMENTS


def _refusal_after_settling(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
) -> str:
    """Why a report the settlement left owed will never settle, or "".

    The checkout first, since it costs no API request, and then the thread.

    Nothing is answered over a WITHHELD state (`report_commits`).
    """
    if state.withheld:
        return ""
    refusal = _checkout_refusal(spec, issue, state)
    if refusal:
        return refusal
    return _UNSETTLEABLE if _refuses_for_good(gh, issue, state) else ""


def _refuses_for_good(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Whether the thread has moved the owed transaction out of reach for good.

    A pull request nobody could read is not one of those: it holds.
    """
    pending = _record_state.read_pending_report(state)
    if pending is None:
        return False
    try:
        pull_request = gh.get_pr(pending.subject.pr_number)
    except Exception:
        log.exception(
            "issue=#%d could not read PR #%d to say whether the report it "
            "owes can still settle; holding for the next tick",
            issue.number, pending.subject.pr_number,
        )
        return False
    return _report_evidence.refuses_for_good(gh, pending, pull_request)


def _checkout_refusal(
    spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
) -> str:
    """Why the checkout a still-owed report stands on can never carry it, or "".

    Loose work first, and only where the status is `readable`: one that is not
    refuses nothing. Then the HEAD, which is the refusal a clean
    checkout can still be sitting on.
    """
    worktree = _worktree_creation._ensure_worktree(
        spec, issue.number,
        branch=_naming._resolve_branch_name(state, spec, issue.number),
    )
    tree = _worktree_status._worktree_status(worktree)
    if not tree.readable:
        return ""
    if tree.paths:
        return _LOOSE_CHECKOUT
    return _moved_off_the_commit(worktree, state)


def _moved_off_the_commit(worktree: Path, state: PinnedState) -> str:
    """Why a clean checkout cannot vouch for a bound transaction, or "".

    Asked of the TRANSACTION alone, since it is the record that names a
    commit: a delivery still waiting to be bound names none, and the binding
    that gives it one refuses a moved checkout where it stands.

    A head nobody could read is no mismatch.
    """
    pending = _record_state.read_pending_report(state)
    if pending is None:
        return ""
    head = _verification_probes._head_sha(worktree)
    if not head or head == pending.subject.source_sha:
        return ""
    return _MOVED_CHECKOUT
